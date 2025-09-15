import alert_detector.sensors.HTS221 as HTS221
import alert_detector.sensors.LPS2X as LPS2X
import alert_detector.sensors.LSM6DS33 as LSM6DS33
import alert_detector.sensors.LIS3MDL as LIS3MDL
import json
import HSM
import os
from datetime import datetime

def get_operation(msg, server_public_key):
    data = get_data_json(msg)

    encrypted_data = HSM.encrypt_data(json.dumps(data).encode(), server_public_key)
    operation_name = msg.payload.decode()
    
    final_payload = {
        "type": f"operation_{operation_name}",
        "timestamp": datetime.now().isoformat(),
        **encrypted_data
    }

    save_backup(final_payload, final_payload["timestamp"])

    return final_payload

def get_data_json(msg):
    sensor_data_hts = HTS221.get_hts221_data()
    sensor_data_lps = LPS2X.get_lps2x_data()
    sensor_data_lsm = LSM6DS33.get_lsm6_data()
    sensor_data_lis = LIS3MDL.get_lis3mdl_data()

    temp_HTS221 = sensor_data_hts['temperature']
    temp_LPS2X = sensor_data_lps['temperature']
    temp = (temp_HTS221 + temp_LPS2X)/2
    hum = sensor_data_hts['humidity']
    pressure = sensor_data_lps['pressure']
    accel = sensor_data_lsm["accel"]
    gyro = sensor_data_lsm["gyro"]
    magn = sensor_data_lis
    
    sensors_data = {
        "temperature": temp,
        "humidity": hum,
        "pressure": pressure,
        "acceleration": accel,
        "gyroscope": gyro,
        "magnetometer": magn,
    }

    return {
        "type": f"operation_{msg.payload.decode()}",
        "sensors_data": sensors_data
    }

def save_backup(data, timestamp, folder="backup_json"):
    os.makedirs(folder, exist_ok=True)

    safe_timestamp = timestamp.replace(":", "-").replace(".", "-")

    filename = f"operation_{safe_timestamp}.json"
    path = os.path.join(folder, filename)

    try:
        with open(path, "w") as f:
            json.dump(data, f, indent=2)
    except Exception as e:
        print(f"Failed to save backup: {e}")
