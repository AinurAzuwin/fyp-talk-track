import streamlit as st
import pandas as pd
import paho.mqtt.client as mqtt
from datetime import datetime
import boto3
import time
import sys
import os
from dotenv import load_dotenv

from utils.session_state import clear_cookies
from utils.ui_components import render_footer

def logout():
    """Clears session state and cookies for logout and forces a rerun."""
    # Clear cookies
    clear_cookies(st.session_state.get('cookies'))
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

# No duplicate logout - remove early sidebar (keep only main sidebar at end)

# Fix Python path for project imports
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '../../')))

load_dotenv()

# Inline get_dynamodb - no external config import needed
def get_dynamodb():
    """Get DynamoDB resource using environment variables"""
    return boto3.resource(
        "dynamodb",
        region_name="ap-southeast-1",
        aws_access_key_id=os.getenv("AWS_ACCESS_KEY_ID") or os.getenv("AWS_ACCESS_KEY"),
        aws_secret_access_key=os.getenv("AWS_SECRET_ACCESS_KEY")
    )

# ---------- MQTT CONFIG ----------
MQTT_BROKER = "67af9257a6114a76bd3e0711e0d49d0d.s1.eu.hivemq.cloud"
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

# ---------- CONNECT MQTT ----------
client = mqtt.Client()
client.username_pw_set(MQTT_USER, MQTT_PASS)

client.tls_set()
client.on_message = on_message

client.connect(MQTT_BROKER, MQTT_PORT)

for t in TOPICS:
    client.subscribe(t)

client.loop_start()

# ---------- FUNCTION: GET LATEST EMOTION ----------
def get_latest_emotion():
    try:
        # Do not use table.scan(): this may require dynamodb:Scan permissions.
        # Without a session-aware key, return no emotion instead.
        return None, None

        items = response.get("Items", [])
        if not items:
            return None, None

        df = pd.DataFrame(items)

        if "emotion" in df.columns and "timestamp" in df.columns:
            df["timestamp"] = pd.to_datetime(df["timestamp"], errors='coerce')
            df = df.dropna(subset=['timestamp'])
            df["timestamp"] = df["timestamp"].dt.tz_localize(None)
            df = df.sort_values("timestamp", ascending=False)
            latest = df.iloc[0]
            return latest["emotion"], latest["timestamp"]
        else:
            st.warning("Table missing 'emotion' or 'timestamp' columns")
            return None, None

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

# 🧠 GET EMOTION FROM DYNAMODB
emotion, emo_time = get_latest_emotion()

# 🟦 TOP SECTION
st.subheader("Current Condition")

col1, col2 = st.columns(2)

with col1:
    current_time = datetime.now().strftime("%H:%M:%S")
    st.metric("🕒 Live Time", current_time)

with col2:
    st.metric("🧠 Emotion", emotion if emotion else "No Data")

# 🚨 ALERT
if emotion:
    if "Stress" in emotion:
        st.error("⚠️ Child is stressed!")
    elif "Calm" in emotion:
        st.success("✅ Child is calm")

# ---------- MQTT LIVE DATA ----------
df = pd.DataFrame(st.session_state.data)

if not df.empty:
    st.subheader("📊 Live Sensor Data")
    
    # Group by topic for better visualization
    topic_charts = df.groupby("topic")["value"].rolling(window=50, min_periods=1).mean().reset_index()
    
    # Create subplots for all sensors
    col1, col2, col3 = st.columns(3)
    with col1:
        for topic in ["emotibit/PPG_RED", "emotibit/PPG_GREEN", "emotibit/PPG_INFRARED", "emotibit/EDA"]:
            topic_df = df[df["topic"] == topic]
            if not topic_df.empty:
                st.line_chart(topic_df.set_index("time")["value"], height=100, use_container_width=True)
    
    with col2:
        for topic in ["emotibit/TEMP_1", "emotibit/THERMOPILE", "emotibit/EDR", "emotibit/EDL"]:
            topic_df = df[df["topic"] == topic]
            if not topic_df.empty:
                st.line_chart(topic_df.set_index("time")["value"], height=100, use_container_width=True)
    
    with col3:
        for topic in ["emotibit/ACC_X", "emotibit/GYRO_X", "emotibit/MAG_X"]:
            topic_df = df[df["topic"] == topic]
            if not topic_df.empty:
                st.line_chart(topic_df.set_index("time")["value"], height=100, use_container_width=True)
    
    # Summary metrics
    st.subheader("📈 Current Values")
    col1, col2, col3, col4 = st.columns(4)
    metrics_data = df.groupby("topic")["value"].last().to_dict()
    for i, (topic, value) in enumerate(list(metrics_data.items())[:16]):
        with locals()[f"col{i%4+1}"]:
            st.metric(topic.split("/")[-1], f"{value:.2f}")
            
else:
    st.info("🔌 Waiting for EmotiBit MQTT data... Check connection to broker.")

# Sidebar logout button (matches therapist page) - unique key to avoid duplicate ID
with st.sidebar:
    st.button("Logout", icon=":material/logout:", help="Click to securely log out", use_container_width=True, key="parent_logout", on_click=logout)

render_footer()

# ---------- AUTO REFRESH EVERY 5 SEC ----------
time.sleep(5)
st.rerun()

