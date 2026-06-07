"""
AWS DynamoDB Handler for storing screening sessions and managing children
Enhanced with better error handling
UPDATED: Added therapist filtering for children list
UPDATED: Added audio completion tracking methods
UPDATED: Added session counter per child
"""

import boto3
from boto3.dynamodb.conditions import Key, Attr
from datetime import datetime
from decimal import Decimal
import uuid
import agent_settings


class DatabaseHandler:
    """Handle DynamoDB operations for screening sessions and children"""
    
    def __init__(self):
        try:
            # Initialize DynamoDB client
            self.dynamodb = boto3.resource(
                'dynamodb',
                aws_access_key_id=agent_settings.AWS_ACCESS_KEY_ID,
                aws_secret_access_key=agent_settings.AWS_SECRET_ACCESS_KEY,
                region_name=agent_settings.AWS_REGION
            )
            
            # Sessions table
            self.sessions_table_name = agent_settings.DYNAMODB_SESSIONS_TABLE_NAME
            self.sessions_table = self.dynamodb.Table(self.sessions_table_name)
            
            # Children table
            self.children_table_name = agent_settings.DYNAMODB_CHILDREN_TABLE_NAME
            self.children_table = self.dynamodb.Table(self.children_table_name)
            
            # Messages table
            self.messages_table_name = agent_settings.DYNAMODB_MESSAGES_TABLE_NAME
            self.messages_table = self.dynamodb.Table(self.messages_table_name)
            
            self.users_table = self.dynamodb.Table('users')

            # Test connection (do not hard-fail the whole handler if one table
            # is missing permissions; children list and session operations may
            # still work independently).
            load_errors = []
            try:
                self.sessions_table.load()
            except Exception as e:
                load_errors.append(f"sessions_table.load(): {e}")
                self.sessions_table = self.sessions_table  # keep handle

            try:
                self.children_table.load()
            except Exception as e:
                load_errors.append(f"children_table.load(): {e}")
                self.children_table = None

            try:
                self.messages_table.load()
            except Exception as e:
                load_errors.append(f"messages_table.load(): {e}")
                self.messages_table = None

            if load_errors:
                print("⚠️ DynamoDB connected with partial permission issues:")
                for err in load_errors:
                    print("   -", err)
            else:
                print(f"✅ DynamoDB connected successfully")
            
        except Exception as e:
            print("X DynamoDB connection failed")
            print(f"   Error: {e}")
            # Keep existing handles unset so UI can fail gracefully.
            self.sessions_table = None
            self.children_table = None
            self.messages_table = None

    
    def _python_to_dynamodb(self, obj):
        """Convert Python types to DynamoDB compatible types"""
        if isinstance(obj, float):
            return Decimal(str(obj))
        elif isinstance(obj, dict):
            return {k: self._python_to_dynamodb(v) for k, v in obj.items()}
        elif isinstance(obj, list):
            return [self._python_to_dynamodb(item) for item in obj]
        return obj
    
    def _dynamodb_to_python(self, obj):
        """Convert DynamoDB Decimal types back to Python types"""
        if isinstance(obj, Decimal):
            return float(obj) if obj % 1 else int(obj)
        elif isinstance(obj, dict):
            return {k: self._dynamodb_to_python(v) for k, v in obj.items()}
        elif isinstance(obj, list):
            return [self._dynamodb_to_python(item) for item in obj]
        return obj
    
    # ==================== CHILDREN OPERATIONS ====================
    
    def get_all_children(self, therapist_id: str = None):
        """Get all children for dropdown selection.

        If therapist_id is provided, first try strict matching on TherapistID.
        If that yields no results, do a best-effort fallback scan matching
        other therapist identifier fields to handle historical data where
        TherapistID was stored differently.
        """
        if not self.children_table:
            return []

        try:
            if therapist_id:
                print(f"🔍 Fetching children for therapist: {therapist_id}")

                children = []

                # 1) Strict match on TherapistID
                try:
                    print("🔍 Attempting children_table.query(TherapistID-index)...")
                    response = self.children_table.query(
                        IndexName='TherapistID-index',
                        KeyConditionExpression=Key('TherapistID').eq(therapist_id)
                    )
                    children = response.get('Items', [])
                    print(f"✅ Found {len(children)} children using TherapistID GSI")
                except Exception as gsi_error:
                    print(f"❌ TherapistID GSI query failed (likely permissions/index): {gsi_error}")
                    try:
                        print("🔍 Attempting children_table.scan(FilterExpression=TherapistID)...")
                        response = self.children_table.scan(
                            FilterExpression=Attr('TherapistID').eq(therapist_id)
                        )
                        children = response.get('Items', [])
                        print(f"✅ Found {len(children)} children using TherapistID scan")
                    except Exception as scan_error:
                        print(f"❌ TherapistID scan failed (likely permissions): {scan_error}")
                        children = []

                # 2) Fallback: historical / inconsistent therapist identifier storage
                if not children:
                    print("🧯 Strict TherapistID match returned 0 children; running fallback scan...")
                    scan_resp = self.children_table.scan()
                    all_children = scan_resp.get('Items', [])

                    # Normalize therapist_id to string for safe comparisons
                    therapist_id_str = str(therapist_id)

                    def matches(child_item: dict) -> bool:
                        # Best-effort matching across likely fields
                        for key in (
                            'TherapistID', 'TherapistName',
                            'therapist_id', 'therapist_name',
                            'TherapistId', 'therapistId',
                            'assigned_therapist_id', 'AssignedTherapistID', 'assignedTherapistId',
                            'AssignedTherapistId'
                        ):
                            if key in child_item and child_item.get(key) is not None:
                                if str(child_item.get(key)) == therapist_id_str:
                                    return True

                        # Some systems may store an embedded object
                        # e.g. { "Therapist": { "ID": "..." } }
                        therapist_obj = child_item.get('Therapist') or child_item.get('therapist')
                        if isinstance(therapist_obj, dict):
                            for embedded_key in ('ID', 'Id', 'TherapistID', 'therapist_id', 'id'):
                                if embedded_key in therapist_obj and therapist_obj.get(embedded_key) is not None:
                                    if str(therapist_obj.get(embedded_key)) == therapist_id_str:
                                        return True

                        return False

                    children = [c for c in all_children if matches(c)]
                    print(f"✅ Fallback scan matched {len(children)} children")

            else:
                # Get all children (admin view)
                print("🔍 Fetching all children")
                response = self.children_table.scan()
                children = response.get('Items', [])

            children.sort(key=lambda x: x.get('Name', x.get('name', '')))
            result = [self._dynamodb_to_python(child) for child in children]

            if result:
                print("📋 Children list:")
                for child in result:
                    print(
                        f"   - {child.get('Name', child.get('name', 'Unknown'))} "
                        f"(ID: {child.get('ChildID', child.get('child_id', 'N/A'))})"
                    )

            return result

        except Exception as e:
            print(f"❌ Error getting children: {e}")
            import traceback
            traceback.print_exc()
            return []

    
    def get_child(self, child_id: str):
        """Get specific child information"""
        if not self.children_table:
            return None
        
        try:
            # Try with ChildID first
            response = self.children_table.get_item(Key={'ChildID': child_id})
            
            if 'Item' in response:
                return self._dynamodb_to_python(response['Item'])
            
            # Fallback to child_id
            response = self.children_table.get_item(Key={'child_id': child_id})
            
            if 'Item' in response:
                return self._dynamodb_to_python(response['Item'])
            
            return None
            
        except Exception as e:
            print(f"Error getting child: {e}")
            return None
    
    # ==================== SESSION OPERATIONS ====================
    
    def _get_next_session_number(self, child_id: str) -> int:
        """
        Get the next session number for a specific child
        
        Args:
            child_id: The child's ID
            
        Returns:
            Next session number (1 for first session, 2 for second, etc.)
        """
        if not self.sessions_table:
            return 1
        
        try:
            # Try to query using GSI if available
            try:
                response = self.sessions_table.query(
                    IndexName='child_id-created_at-index',
                    KeyConditionExpression=Key('child_id').eq(child_id),
                    ScanIndexForward=False,  # Sort descending
                    Limit=1
                )
                items = response.get('Items', [])
            except Exception as gsi_error:
                print(f"⚠️ GSI not available for session count, using scan: {gsi_error}")
                # Fallback to scan
                response = self.sessions_table.scan(
                    FilterExpression=Attr('child_id').eq(child_id)
                )
                items = response.get('Items', [])
            
            if not items:
                # First session for this child
                return 1

            
            # Find the highest session number
            max_session_num = 0
            for item in items:
                session_num = item.get('session_number', 0)
                if isinstance(session_num, Decimal):
                    session_num = int(session_num)
                max_session_num = max(max_session_num, session_num)
            
            return max_session_num + 1
            
        except Exception as e:
            print(f"⚠️ Error calculating session number: {e}")
            import traceback
            traceback.print_exc()
            # Default to 1 on error
            return 1
    
    def create_session(self, session_id: str, child_id: str, 
                      clinician_id: str, metadata: dict = None) -> bool:
        """
        Create a new screening session
        
        Args:
            session_id: Unique session identifier
            child_id: ID of the child being screened
            clinician_id: ID of the therapist/clinician (REQUIRED)
            metadata: Additional session metadata
        
        Returns:
            True if successful, False otherwise
        """
        if not self.sessions_table:
            print("❌ Sessions table not initialized")
            return False
        
        if not clinician_id:
            print("❌ clinician_id is required but was not provided")
            return False
        
        try:
            timestamp = datetime.utcnow().isoformat()
            
            # Get child information
            child = self.get_child(child_id)
            child_name = child.get('Name', child.get('name', 'Unknown')) if child else 'Unknown'
            
            # Calculate session number for this child
            session_number = self._get_next_session_number(child_id)
            
            item = {
                'session_id': session_id,
                'child_id': child_id,
                'child_name': child_name,
                'clinician_id': clinician_id,  # No fallback - must be valid
                'session_number': session_number,  # NEW: Session counter per child
                'created_at': timestamp,
                'status': 'active',
                'metadata': metadata or {}
            }
            
            item = self._python_to_dynamodb(item)
            self.sessions_table.put_item(Item=item)
            
            print(f"✅ Session created: {session_id}")
            print(f"   Child: {child_name} ({child_id})")
            print(f"   Session Number: #{session_number}")
            print(f"   Clinician/Therapist: {clinician_id}")
            return True
            
        except Exception as e:
            print(f"❌ Error creating session: {e}")
            import traceback
            traceback.print_exc()
            return False
    
    def update_session_metadata(self, session_id: str, metadata_updates: dict) -> bool:
        """
        Update session metadata fields
        
        Args:
            session_id: Session ID to update
            metadata_updates: Dictionary of metadata fields to update
            
        Returns:
            True if successful, False otherwise
        """
        if not self.sessions_table:
            print("❌ Sessions table not initialized")
            return False
        
        try:
            # First get the current session to get existing metadata
            response = self.sessions_table.get_item(Key={'session_id': session_id})
            
            if 'Item' not in response:
                print(f"❌ Session {session_id} not found")
                return False
            
            current_metadata = response['Item'].get('metadata', {})
            
            # Merge with new updates
            updated_metadata = {**current_metadata, **metadata_updates}
            updated_metadata = self._python_to_dynamodb(updated_metadata)
            
            # Update the session
            self.sessions_table.update_item(
                Key={'session_id': session_id},
                UpdateExpression='SET metadata = :metadata',
                ExpressionAttributeValues={
                    ':metadata': updated_metadata
                }
            )
            
            print(f"✅ Session metadata updated: {session_id}")
            print(f"   Updates: {metadata_updates}")
            return True
            
        except Exception as e:
            print(f"❌ Error updating session metadata: {e}")
            import traceback
            traceback.print_exc()
            return False
    
    def signal_audio_playing(self, session_id: str) -> bool:
        """Signal that audio is currently playing in child interface"""
        return self.update_session_metadata(session_id, {'audio_playing': True})
    
    def signal_audio_complete(self, session_id: str) -> bool:
        """Signal that audio playback has completed in child interface"""
        return self.update_session_metadata(session_id, {'audio_playing': False})
    
    def is_audio_playing(self, session_id: str) -> bool:
        """Check if audio is currently playing"""
        try:
            response = self.sessions_table.get_item(Key={'session_id': session_id})
            if 'Item' in response:
                metadata = response['Item'].get('metadata', {})
                return metadata.get('audio_playing', False)
            return False
        except Exception as e:
            print(f"❌ Error checking audio status: {e}")
            return False
    
    def end_session(self, session_id: str):
        """Mark session as completed"""
        if not self.sessions_table:
            print("❌ Sessions table not initialized")
            return False
        
        try:
            timestamp = datetime.utcnow().isoformat()
            
            self.sessions_table.update_item(
                Key={'session_id': session_id},
                UpdateExpression='SET #status = :status, ended_at = :ended_at',
                ExpressionAttributeNames={'#status': 'status'},
                ExpressionAttributeValues={
                    ':status': 'completed',
                    ':ended_at': timestamp
                }
            )
            
            print(f"✅ Session ended: {session_id} at {timestamp}")
            return True
            
        except Exception as e:
            print(f"❌ Error ending session: {e}")
            import traceback
            traceback.print_exc()
            return False
    
    def get_session(self, session_id: str):
        """Retrieve a session with its messages"""
        if not self.sessions_table:
            return None
        
        try:
            response = self.sessions_table.get_item(Key={'session_id': session_id})
            
            if 'Item' in response:
                session = self._dynamodb_to_python(response['Item'])
                
                # Get messages for this session
                messages = self.get_session_messages(session_id)
                session['messages'] = messages
                
                return session
            return None
            
        except Exception as e:
            print(f"Error retrieving session: {e}")
            return None
    
    def get_all_sessions(self, limit: int = 5000):
        """Get all sessions (most recent first)"""
        if not self.sessions_table:
            return []
        
        try:
            response = self.sessions_table.scan(Limit=limit)
            items = response.get('Items', [])
            
            items = [self._dynamodb_to_python(item) for item in items]
            items.sort(key=lambda x: x.get('created_at', ''), reverse=True)
            
            return items
            
        except Exception as e:
            print(f"Error retrieving sessions: {e}")
            return []
    
    # ==================== MESSAGE OPERATIONS ====================
    
    def add_message(self, session_id: str, role: str, content: str, metadata: dict = None):
        """Append a message to the in-session transcript.

        IMPORTANT:
        - Your `messages` DynamoDB table has only `session_id` as PK and **NO sort key**.
        - That means `put_item` with the same `session_id` overwrites previous rows.

        To preserve ALL messages, we store them as an append-only list inside a
        single DynamoDB item per `session_id`.
        """
        if not self.messages_table:
            print("❌ Messages table not initialized")
            return False

        try:
            message_id = str(uuid.uuid4())
            timestamp = datetime.utcnow().isoformat()

            # DynamoDB table was recreated with sort-key name = 'Timestamp'
            # Your code must write the item attribute with the exact same name.
            message = {
                'message_id': message_id,
                'session_id': session_id,
                'Timestamp': timestamp,
                'role': role,
                'content': content
            }


            if metadata:
                exclude_fields = {'raw_response', 'debug_info', 'internal_state'}
                filtered_metadata = {k: v for k, v in metadata.items() if k not in exclude_fields}
                if filtered_metadata:
                    message['metadata'] = filtered_metadata

            message = self._python_to_dynamodb(message)

            # Write a separate item per message.
            # PK = session_id, SK = timestamp
            # (DynamoDB will use `timestamp` as the sort key if your table is configured that way.)
            self.messages_table.put_item(Item=message)

            print(f"✅ Stored message item: {message_id} for session {session_id} at {timestamp}")
            return True

        except Exception as e:

            print(f"❌ Error adding message: {e}")
            import traceback
            traceback.print_exc()
            return False

    
    def get_session_messages(self, session_id: str):
        """Get all messages for a session"""
        if not self.messages_table:
            print("❌ Messages table not initialized")
            return []
        
        try:
            print(f"🔍 Querying messages for session: {session_id}")
            
            # Separate items mode:
            # Table schema: PK=session_id, SK=timestamp
            response = self.messages_table.query(
                KeyConditionExpression=Key('session_id').eq(session_id),
                ScanIndexForward=True,  # ascending by timestamp
            )
            items = response.get('Items', [])

            result = [self._dynamodb_to_python(item) for item in items]


            if result:
                print(f"   📋 Messages for session {session_id}:")
                

                for idx, msg in enumerate(result):
                    print(f"      {idx+1}. [{msg.get('role')}] {msg.get('content')[:40]}... (ID: {msg.get('message_id')[:8]}...)")
            else:
                print(f"   📋 No messages found for session {session_id}")

            # Backward compatibility: if table contains a single legacy item with
            # the old top-level message fields, convert it to messages_list.
            if not result and item:
                legacy_msg = {
                    'message_id': item.get('message_id'),
                    'session_id': item.get('session_id'),
                    # Support both old key name 'timestamp' and new key name 'Timestamp'
                    'timestamp': item.get('timestamp') or item.get('Timestamp'),
                    'role': item.get('role'),
                    'content': item.get('content'),
                    'metadata': item.get('metadata')
                }

                # Only accept if it looks like a message
                if legacy_msg.get('role') is not None and legacy_msg.get('content') is not None:
                    result = [self._dynamodb_to_python(legacy_msg)]
                    # Persist it back into the new list format so future reads are consistent
                    self.messages_table.update_item(
                        Key={'session_id': session_id},
                        UpdateExpression='SET messages_list = :ml',
                        ExpressionAttributeValues={':ml': result}
                    )

            return result

        except Exception as e:
            print(f"❌ Error getting messages: {e}")
            import traceback
            traceback.print_exc()
            return []

    
    # ==================== CLINICIAN NOTES ====================
    
    def add_clinician_note(self, session_id: str, note: str):
        """Add a clinician observation note"""
        if not self.sessions_table:
            return False
        
        try:
            response = self.sessions_table.get_item(Key={'session_id': session_id})
            
            if 'Item' not in response:
                print(f"Session {session_id} not found")
                return False
            
            item = response['Item']
            notes = item.get('clinician_notes', [])
            
            note_item = {
                'note': note,
                'timestamp': datetime.utcnow().isoformat()
            }
            
            notes.append(note_item)
            
            self.sessions_table.update_item(
                Key={'session_id': session_id},
                UpdateExpression='SET clinician_notes = :notes',
                ExpressionAttributeValues={':notes': notes}
            )
            
            print(f"✅ Note added to session: {session_id}")
            return True
            
        except Exception as e:
            print(f"❌ Error adding note: {e}")
            return False
        
    def get_parent_name(self, parent_id):
        """Fetch parent FullName from users table using ParentID (which is UserID)"""
        if not self.users_table or not parent_id:
            return "Unknown"
        
        try:
            # Assuming UserID is the Primary Key in 'users' table
            response = self.users_table.get_item(Key={'UserID': parent_id})
            
            if 'Item' in response:
                return response['Item'].get('FullName', 'Unknown')
            return "Unknown"
        except Exception as e:
            print(f"Error fetching parent name: {e}")
            return "Error"


# NOTE:
# The following helper methods were previously defined outside the class.
# They are not required for message transcript storage.
# Keeping them as module-level functions (with `self` parameter) can cause
# confusion during debugging, so they were removed.

