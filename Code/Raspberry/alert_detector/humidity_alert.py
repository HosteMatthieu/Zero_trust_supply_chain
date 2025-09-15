import alert_detector.sensors.HTS221 as HTS221
import time

# =========================
# Humidity Alert Thresholds
# =========================
HUM_THRESHOLD_MAX = 70.0  # %RH
HUM_THRESHOLD_MIN = 20.0  # %RH

def check_humidity_alert():
    """Checks for humidity alert based on HTS221 sensor data."""
    sensor_data = HTS221.get_hts221_data()
    if not sensor_data:
        return None

    humidity = sensor_data['humidity']
    alert_hum_detected = False
    message_alert_hum = None

    if humidity > HUM_THRESHOLD_MAX:
        message_alert_hum = (
            f"!!! HUMIDITY ALERT HIGH !!! Humidity ({humidity}%) exceeds max threshold ({HUM_THRESHOLD_MAX}%)"
        )
        alert_hum_detected = True
    elif humidity < HUM_THRESHOLD_MIN:
        message_alert_hum = (
            f"!!! HUMIDITY ALERT LOW !!! Humidity ({humidity}%) is below min threshold ({HUM_THRESHOLD_MIN}%)"
        )
        alert_hum_detected = True

    return {
        "humidity": humidity,
        "alert_hum_detected": alert_hum_detected,
        "message_alert_hum": message_alert_hum
    }

# ===============================
# Main for humidity alert testing
# ===============================
if __name__ == "__main__":
    print(f"\n--- Humidity Alert Detection ---")
    print(f"Thresholds: MIN {HUM_THRESHOLD_MIN}% / MAX {HUM_THRESHOLD_MAX}%")
    print("Press Ctrl+C to stop.\n")

    while True:
        hum_alert = check_humidity_alert()

        if hum_alert:
            print(f"Humidity: {hum_alert['humidity']:.2f}%")
            if hum_alert["alert_hum_detected"]:
                print(hum_alert["message_alert_hum"])
            else:
                print("Humidity is within acceptable limits.")
        else:
            print("Failed to read humidity data.")

        print("-" * 50)
        time.sleep(1)
