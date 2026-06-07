import paho.mqtt.client as mqtt
from datetime import datetime
import time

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

data_count = 0

def on_connect(client, userdata, flags, rc):
    print(f"Connected with result code {rc}")
    for topic in TOPICS:
        client.subscribe(topic)
        print(f"Subscribed to {topic}")

def on_message(client, userdata, msg):
    global data_count
    value = msg.payload.decode()
    print(f"{datetime.now()} | Topic: {msg.topic} | Value: {value}")
    data_count += 1
    if data_count % 10 == 0:
        print(f"Total messages received: {data_count}")

client = mqtt.Client()
client.username_pw_set(MQTT_USER, MQTT_PASS)
client.tls_set()  # Enable TLS
client.on_connect = on_connect
client.on_message = on_message

print("Connecting to MQTT broker...")
client.connect(MQTT_BROKER, MQTT_PORT)
client.loop_forever()

