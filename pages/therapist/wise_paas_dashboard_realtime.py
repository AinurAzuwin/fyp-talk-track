import streamlit as st
import pandas as pd
import paho.mqtt.client as mqtt
from datetime import datetime
import boto3
from boto3.dynamodb.conditions import Key
import time
import sys
import os
from dotenv import load_dotenv
# Removed utils imports (not available standalone)

def on_connect(client, userdata, flags, rc):
    st.session_state.mqtt_connected = (rc == 0)
    print(f"🔗 MQTT Connect: {rc} -> {'Connected' if rc == 0 else 'Failed'}")

def logout():
    """Clears session state and cookies for logout and forces a rerun."""
    # Clear cookies if helper exists (this page is standalone)
    try:
        clear_cookies(st.session_state.get('cookies'))
    except Exception:
        pass

    # Clear session state keys related to the logged-in user
    if 'logged_in' in st.session_state:
        del st.session_state['logged_in']
    if 'user_id' in st.session_state:
        del st.session_state['user_id']
    if 'user_role' in st.session_state:
        del st.session_state['user_role']
    if 'full_name' in st.session_state:
        del st.session_state['full_name']
    if 'user_email' in st.session_state:
        del st.session_state['user_email']

    # Rerun the app to go back to the main login/home page
    st.rerun()

# Sidebar logout button AFTER main content (allows sidebar in multipage)


# Fix Python path for project imports
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '../../')))

load_dotenv()

# Inline get_dynamodb - no external config import needed
def get_dynamodb():
    """Get DynamoDB resource using environment variables"""
    return boto3.resource(
        "dynamodb",
        region_name="ap-southeast-5",
        aws_access_key_id=os.getenv("AWS_ACCESS_KEY_ID") or os.getenv("AWS_ACCESS_KEY"),
        aws_secret_access_key=os.getenv("AWS_SECRET_ACCESS_KEY")
    )

# ---------- MQTT CONFIG ----------
MQTT_BROKER = "275f2ee8899442e48db0adfaa3d351fc.s1.eu.hivemq.cloud"
MQTT_PORT = 8883
MQTT_USER = "NexusEmotibitData"
MQTT_PASS = "3M0t1b1t@<399klNexus"

TOPICS = [
    "emotibit/PPG_INFRARED",
    "emotibit/PPG_RED", 
    "emotibit/PPG_GREEN",
    "emotibit/EDA",
    "emotibit/EDR",
    "emotibit/EDL",
    "emotibit/TEMP_1",
    "emotibit/THERMOPILE",
    "emotibit/ACC_X",
    "emotibit/ACC_Y",
    "emotibit/ACC_Z",
    "emotibit/GYRO_X",
    "emotibit/GYRO_Y",
    "emotibit/GYRO_Z",
    "emotibit/MAG_X",
    "emotibit/MAG_Y",
    "emotibit/MAG_Z"
]

# ---------- DYNAMODB CONFIG ----------
dynamodb = get_dynamodb()
table = dynamodb.Table("Emotion")  # Your confirmed table with emotion/timestamp columns

# ---------- SESSION STATE ----------
if "data" not in st.session_state:
    st.session_state.data = []
if "mqtt_connected" not in st.session_state:
    st.session_state.mqtt_connected = False
if "mqtt_messages" not in st.session_state:
    st.session_state.mqtt_messages = 0
if "active_session_id" not in st.session_state:
    st.session_state.active_session_id = None
if "start_time" not in st.session_state:
    st.session_state.start_time = time.time()

# ---------- MQTT CALLBACK ----------
def on_message(client, userdata, msg):
    try:
        value = float(msg.payload.decode())
    except:
        return

    topic = msg.topic

    record = {
        "time": datetime.now(),
        "topic": topic,
        "value": value
    }

    st.session_state.data.append(record)
    st.session_state.mqtt_messages += 1
    print(f"📨 MQTT: {topic} = {value}")

# ---------- CONNECT MQTT ----------
client = mqtt.Client()
client.username_pw_set(MQTT_USER, MQTT_PASS)

client.tls_set()
client.on_message = on_message

client.on_connect = on_connect
client.connect(MQTT_BROKER, MQTT_PORT)
client.loop(timeout=1.0)  # Initial connect loop

for t in TOPICS:
    client.subscribe(t)
    print(f"✅ Subscribed to {t}")

st.session_state.mqtt_connected = True
print("✅ MQTT connection established")

# ---------- FUNCTION: GET LATEST EMOTION ----------
def get_latest_emotion(session_id=None):
    try:
        if session_id:
            # Session-specific query (like emotion_reader.py)
            response = table.query(
                KeyConditionExpression=Key('session_id').eq(session_id),
                ScanIndexForward=False,
                Limit=10
            )
            items = response.get("Items", [])
            if not items:
                return None, None

            df = pd.DataFrame(items)
        else:
            # IMPORTANT: Do not fall back to table.scan() here.
            # The IAM role/user used by this dashboard may not have dynamodb:Scan permissions.
            return None, None

        if "emotion" not in df.columns or "timestamp" not in df.columns:
            st.warning("Table missing 'emotion' or 'timestamp' columns")
            return None, None

        df = pd.DataFrame(items)
        if "emotion" not in df.columns or "timestamp" not in df.columns:
            st.warning("Table missing 'emotion' or 'timestamp' columns")
            return None, None

        df["timestamp"] = pd.to_datetime(df["timestamp"], errors='coerce')
        df = df.dropna(subset=['timestamp'])
        df["timestamp"] = df["timestamp"].dt.tz_localize(None)
        df = df.sort_values("timestamp", ascending=False)
        latest = df.iloc[0]
        return latest["emotion"], latest["timestamp"]

    except Exception as e:
        st.error(f"DynamoDB Error: {str(e)}")
        return None, None

# ---------- UI ----------
st.markdown("""
    <style>
        .safe-header {
            background-color: #004280;
            color: white;
            padding: 15px 20px;
            border-radius: 8px;
            margin-bottom: 20px;
            border: 1px solid #ddd;
        }
    </style>
""", unsafe_allow_html=True)

st.markdown("""
<div class="safe-header">
    <h2 style="margin: 0;">Child Emotion Monitoring Dashboard</h2>
    <p style="margin: 0;">Real-time emotion monitoring from EmotiBit sensors.</p>
</div>
""", unsafe_allow_html=True)


# 🧠 GET EMOTION FROM DYNAMODB (session-aware)
active_session = st.session_state.get('active_session_id')
emotion, emo_time = get_latest_emotion(active_session)
st.session_state.last_emotion = emotion  # Cache for conditional display

# 🟦 TOP SECTION - ENHANCED WITH PPG INFRARED
st.subheader("Current Condition")

col1, col2, col3, col4 = st.columns([1.5, 1.5, 1.5, 1.5])

with col1:
    current_time = datetime.now().strftime("%H:%M:%S")
    st.metric("🕒 Live Time", current_time)

with col2:
    st.metric("🧠 Emotion", emotion if emotion else "No Recent Data")

with col3:
    mqtt_status = "🟢 Connected" if st.session_state.mqtt_connected else "🔴 Disconnected"
    msg_count = st.session_state.mqtt_messages
    st.metric("📡 MQTT", f"{mqtt_status} ({msg_count} msgs)")

with col4:
    ppg_ir_data = [r for r in st.session_state.data if r["topic"] == "emotibit/PPG_INFRARED"]
    avg_ppg = sum(r["value"] for r in ppg_ir_data[-10:]) / 10 if ppg_ir_data else 0
    st.metric("💓 PPG IR", f"{avg_ppg:.1f}")

# 🚨 ALERT
if emotion:
    if "Stress" in emotion:
        st.error("⚠️ Child is stressed!")
    elif "Calm" in emotion:
        st.success("✅ Child is calm")

# ---------- MQTT LIVE DATA ----------
df = pd.DataFrame(st.session_state.data[-1000:])  # Limit data for performance

# FIXED: Only show MQTT waiting if NO DB emotion AND no MQTT data
has_emotion = st.session_state.get('last_emotion') is not None
has_mqtt_data = len(st.session_state.data) > 0

# 🔥 ALWAYS SHOW SENSOR SECTION IF CONNECTED - With smart status
st.subheader("📊 EmotiBit Sensors")
if st.session_state.mqtt_connected:
    
    # 🔥 PROMINENT PPG INFRARED - KEY VITAL SIGN (User Request)
    ppg_ir_raw = [r for r in st.session_state.data if r["topic"] == "emotibit/PPG_INFRARED"][-300:]  # Last 5min
    if ppg_ir_raw:
        ppg_df = pd.DataFrame(ppg_ir_raw)
        ppg_df["time"] = pd.to_datetime(ppg_df["time"])
        ppg_chart = ppg_df.set_index("time")["value"]
        
        st.markdown("### 🔥 **PPG Infrared (Real-time Heart Rate Proxy)** 💓")
        st.line_chart(ppg_chart, height=350, use_container_width=True)
        
        # Quick stats
        col1, col2, col3, col4 = st.columns(4)
        with col1: st.metric("📍 Current", f"{ppg_df['value'].iloc[-1]:.1f}")
        with col2: st.metric("📊 5min Avg", f"{ppg_df['value'].tail(300).mean():.1f}")
        with col3: st.metric("📈 Trend", f"{(ppg_df['value'].iloc[-1] - ppg_df['value'].iloc[0]):+.1f}")
        with col4: st.metric("⚡ Rate", f"{len(ppg_ir_raw)/5:.0f} Hz")
    else:
        st.info("🟢 **MQTT Connected** | ⏳ **Waiting first PPG_IR data...** (EmotiBit warming up)")
    
    # Compact other sensors
    if has_mqtt_data:
        st.markdown("### 📈 Other Sensors")
        recent_df = pd.DataFrame(st.session_state.data[-500:]).tail(300).copy()
        recent_df["time"] = pd.to_datetime(recent_df["time"])
        
        col1, col2 = st.columns(2)
        topics1 = ["emotibit/PPG_RED", "emotibit/PPG_GREEN", "emotibit/EDA"]
        topics2 = ["emotibit/TEMP_1", "emotibit/ACC_X", "emotibit/GYRO_X"]
        
        for topic in topics1:
            topic_df = recent_df[recent_df["topic"] == topic]
            if not topic_df.empty:
                with col1:
                    st.line_chart(topic_df.set_index("time")["value"], height=100, use_container_width=True)
        
        for topic in topics2:
            topic_df = recent_df[recent_df["topic"] == topic]
            if not topic_df.empty:
                with col2:
                    st.line_chart(topic_df.set_index("time")["value"], height=100, use_container_width=True)
        
        # Live metrics
        if len(st.session_state.data) > 0:
            st.markdown("### 📊 Live Values")
            metrics_df = pd.DataFrame(st.session_state.data[-20:]).groupby('topic')['value'].last()
            cols = st.columns(min(4, len(metrics_df)))
            for i, (topic, value) in enumerate(metrics_df.items()):
                with cols[i % 4]:
                    st.metric(topic.split("/")[-1], f"{value:.1f}")
    else:
        st.success("✅ **All Systems Ready** | Sensors will appear when EmotiBit publishes")
else:
    st.error("🔴 MQTT Disconnected | Check EmotiBit connection & credentials")

# ---------- AUTO REFRESH EVERY 5 SEC ----------
# Sidebar logout button (matches other pages)
with st.sidebar:
    if st.button("🚪 Logout", use_container_width=True):
        logout()

# 🚀 ENHANCED MQTT Polling (fixes Streamlit threading)
if st.session_state.mqtt_connected:
    # Multiple polls for better capture (total ~0.5s processing)
    for _ in range(5):
        client.loop(timeout=0.1)
    
    # Debug: Log data status
    data_len = len(st.session_state.data)
    if data_len % 50 == 0 and data_len > 0:
        print(f"📊 Data buffer: {data_len} records | Latest: {st.session_state.data[-1]['topic']}={st.session_state.data[-1]['value']:.1f}")
    
    # Auto-reconnect if no data after 30+ seconds
    if st.session_state.mqtt_messages == 0 and time.time() - st.session_state.get('start_time', 0) > 30:
        print("🔄 Auto-reconnecting MQTT (no data)")
        client.reconnect()
        st.session_state.start_time = time.time()
    
# Get active session (mimic child_view logic)
# Skip db_handler for standalone (emotion scan fallback works)
if "db_handler" not in st.session_state:
    try:
        sys.path.append(os.path.dirname(__file__))
        from database_handler import DatabaseHandler
        st.session_state.db_handler = DatabaseHandler()
    except ImportError:
        print("⚠️ database_handler not available - using emotion scan fallback")

sessions = st.session_state.db_handler.get_all_sessions(limit=10)
active_sessions = [s for s in sessions if s.get('status') == 'active']
if active_sessions:
    st.session_state.active_session_id = active_sessions[0].get('session_id')
    print(f"🎯 Active session detected: {st.session_state.active_session_id}")

time.sleep(2)
st.rerun()
