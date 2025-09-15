import time
import alert_detector.sensors.LPS2X as LPS2X

# =========================
# Pressure Alert Thresholds
# =========================
PRESSURE_THRESHOLD_MAX = 1100.0  # hPa
PRESSURE_THRESHOLD_MIN = 950.0   # hPa

def check_pressure_alert():
    """
    Checks pressure from LPS2X and returns alert if out of bounds.
    Returns a dictionary with the current pressure, alert status and message.
    """
    data = LPS2X.get_lps2x_data()
    if not data:
        return None

    pressure = data['pressure']
    alert_detected = False
    message = None

    if pressure > PRESSURE_THRESHOLD_MAX:
        message = f"!!! PRESSURE ALERT HIGH !!! Pressure = {pressure} hPa exceeds max threshold = {PRESSURE_THRESHOLD_MAX} hPa"
        alert_detected = True
    elif pressure < PRESSURE_THRESHOLD_MIN:
        message = f"!!! PRESSURE ALERT LOW !!! Pressure = {pressure} hPa is below min threshold = {PRESSURE_THRESHOLD_MIN} hPa"
        alert_detected = True

    return {
        "pressure": pressure,
        "alert_detected": alert_detected,
        "message": message
    }

# ==========================
# Main execution for testing
# ==========================
if __name__ == "__main__":
    print("\n--- Pressure Alert Detection ---")
    print(f"Thresholds: MIN {PRESSURE_THRESHOLD_MIN} hPa / MAX {PRESSURE_THRESHOLD_MAX} hPa")
    print("Press Ctrl+C to stop.\n")

    while True:
        result = check_pressure_alert()

        if result:
            print(f"Current Pressure: {result['pressure']:.2f} hPa")
            if result['alert_detected']:
                print(result['message'])
            else:
                print("Pressure is within acceptable limits.")
        else:
            print("Error: Unable to read pressure data from LPS2X.")

        print("-" * 50)
        time.sleep(1)
