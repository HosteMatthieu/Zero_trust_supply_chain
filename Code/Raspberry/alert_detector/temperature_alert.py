import alert_detector.sensors.HTS221 as HTS221
import alert_detector.sensors.LPS2X as LPS2X
import time

# ============================
# Temperature Alert Thresholds
# ============================
TEMP_THRESHOLD_MAX = 50.0  # °C
TEMP_THRESHOLD_MIN = 20.0  # °C

def check_temperature_alert():
    """Checks for temperature alert based on HTS221 sensor data."""
    sensor_data_hts = HTS221.get_hts221_data()
    sensor_data_lps = LPS2X.get_lps2x_data()
    if not sensor_data_hts or not sensor_data_lps:
        return None

    temperature = (sensor_data_hts['temperature']+sensor_data_lps['temperature'])/2
    alert_temp_detected = False
    message_alert_temp = None

    if temperature > TEMP_THRESHOLD_MAX:
        message_alert_temp = (
            f"!!! TEMPERATURE ALERT HIGH !!! Temperature ({temperature}°C) exceeds max threshold ({TEMP_THRESHOLD_MAX}°C)"
        )
        alert_temp_detected = True
    elif temperature < TEMP_THRESHOLD_MIN:
        message_alert_temp = (
            f"!!! TEMPERATURE ALERT LOW !!! Temperature ({temperature}°C) is below min threshold ({TEMP_THRESHOLD_MIN}°C)"
        )
        alert_temp_detected = True

    return {
        "temperature": temperature,
        "alert_temp_detected": alert_temp_detected,
        "message_alert_temp": message_alert_temp
    }

# ==================================
# Main for temperature alert testing
# ==================================
if __name__ == "__main__":
    print(f"\n--- Temperature Alert Detection ---")
    print(f"Thresholds: MIN {TEMP_THRESHOLD_MIN}°C / MAX {TEMP_THRESHOLD_MAX}°C")
    print("Press Ctrl+C to stop.\n")

    while True:
        temp_alert = check_temperature_alert()

        if temp_alert:
            print(f"Temperature: {temp_alert['temperature']:.2f}°C")
            if temp_alert["alert_temp_detected"]:
                print(temp_alert["message_alert_temp"])
            else:
                print("Temperature is within acceptable limits.")
        else:
            print("Failed to read temperature data.")

        print("-" * 50)
        time.sleep(1)
