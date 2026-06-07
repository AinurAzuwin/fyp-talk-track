# CRUD child data

from config.aws_config import get_dynamodb
from boto3.dynamodb.conditions import Attr
from datetime import datetime
import decimal


def to_dynamodb_value(value):
    try:
        import pandas as pd
        import math
        if pd.isna(value) or value is None:
            return None
        if isinstance(value, float) and (math.isinf(value) or math.isnan(value)):
            return None
    except:
        pass
    try:
        return decimal.Decimal(str(value))
    except:
        return value

dynamodb = get_dynamodb()
children_table = dynamodb.Table("children")

def create_child(child_id, name, dob, parent_id, gender, language_background, diagnosis, ic_number, therapist_id=None, registration_date=None):
    item = {
        "ChildID": child_id,
        "Name": name,
        "DOB": dob,
        "ParentID": parent_id,
        "Gender": gender,
        "LanguageBackground": language_background,
        "Diagnosis": diagnosis,
        "ICNumber": ic_number,
        "TherapistID": therapist_id,
        "RegistrationDate": registration_date or datetime.utcnow().isoformat(),
    }
    return children_table.put_item(Item=item)

def assign_therapist_to_child(child_id, therapist_id, therapist_name):
    return children_table.update_item(
        Key={"ChildID": child_id},
        UpdateExpression="SET TherapistID = :t, TherapistName = :n",
        ExpressionAttributeValues={":t": therapist_id, ":n": therapist_name},
        ReturnValues="UPDATED_NEW"
    )

def get_children_by_parent(parent_id):
    response = children_table.scan(
        FilterExpression=Attr("ParentID").eq(parent_id)
    )
    return response.get("Items", [])

def get_children_by_therapist(therapist_id):
    response = children_table.scan(
        FilterExpression=Attr("TherapistID").eq(therapist_id)
    )
    return response.get("Items", [])

def update_child(child_id, updates):
    """
    Update child fields. updates is a dict of field: value
    """
    valid_updates = {
        k: v for k, v in updates.items()
        if to_dynamodb_value(v) is not None
    }

    if not valid_updates:
        return True

    update_parts = []
    expression_attribute_names = {}
    expression_attribute_values = {}

    for key, value in valid_updates.items():
        name_placeholder = f"#{key}"
        value_placeholder = f":{key}"

        update_parts.append(
            f"{name_placeholder} = {value_placeholder}"
        )

        expression_attribute_names[name_placeholder] = key
        expression_attribute_values[value_placeholder] = to_dynamodb_value(value)

    update_expression = "SET " + ", ".join(update_parts)

    children_table.update_item(
        Key={"ChildID": child_id},
        UpdateExpression=update_expression,
        ExpressionAttributeNames=expression_attribute_names,
        ExpressionAttributeValues=expression_attribute_values
    )

    return True

def get_all_children():
    response = children_table.scan()
    return response.get("Items", [])
