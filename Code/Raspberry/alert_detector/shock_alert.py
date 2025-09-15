import time
import alert_detector.sensors.LIS3MDL as LIS3MDL
import alert_detector.sensors.LSM6DS33 as LSM6DS33

# ================================
# Shock Alert Thresholds
# ================================
ACCEL_THRESHOLD = 1.0   # g
GYRO_THRESHOLD = 100.0  # degrees per second (°/s)
MAG_THRESHOLD = 50.0    # microtesla (µT)

# Previous sensor readings initialization
previous_accel = None
previous_gyro = None
previous_mag = None

def check_shock_alert():
    """
    Checks for shock alert based on sudden changes between consecutive measurements
    of accelerometer, gyroscope, and magnetometer.
    Alert triggers if at least two sensors exceed their thresholds.
    """
    global previous_accel, previous_gyro, previous_mag

    # Read current sensor data
    current_accel = LSM6DS33.get_lsm6_data()["accel"]  # dict with x,y,z in g
    current_gyro = LSM6DS33.get_lsm6_data()["gyro"]    # dict with x,y,z in °/s
    current_mag = LIS3MDL.get_lis3mdl_data()            # dict with x,y,z in µT

    if previous_accel is None:
        # First measurement - store and return no alert
        previous_accel = current_accel
        previous_gyro = current_gyro
        previous_mag = current_mag
        return None

    # Calculate max delta for each sensor
    acc_delta = max(abs(current_accel[axis] - previous_accel[axis]) for axis in current_accel)
    gyro_delta = max(abs(current_gyro[axis] - previous_gyro[axis]) for axis in current_gyro)
    mag_delta = max(abs(current_mag[axis] - previous_mag[axis]) for axis in current_mag)

    # Update previous readings
    previous_accel = current_accel
    previous_gyro = current_gyro
    previous_mag = current_mag

    # Count thresholds exceeded
    triggered = sum([
        acc_delta > ACCEL_THRESHOLD,
        gyro_delta > GYRO_THRESHOLD,
        mag_delta > MAG_THRESHOLD
    ])

    alert_triggered = triggered >= 2

    message = None
    if alert_triggered:
        message = (f"!!! SHOCK ALERT !!!\n"
                   f"Accel variation = {acc_delta:.2f} g (threshold {ACCEL_THRESHOLD})\n"
                   f"Gyro variation = {gyro_delta:.2f} °/s (threshold {GYRO_THRESHOLD})\n"
                   f"Mag variation = {mag_delta:.2f} µT (threshold {MAG_THRESHOLD})")

    return {
        "accel": current_accel,
        "gyro": current_gyro,
        "mag": current_mag,
        "acc_delta": acc_delta,
        "gyro_delta": gyro_delta,
        "mag_delta": mag_delta,
        "alert_triggered": alert_triggered,
        "message": message
    }

# ================================
# Main for shock alert testing
# ================================
if __name__ == "__main__":
    print("\n--- SHOCK DETECTION BASED ON SUDDEN CHANGE ---")
    print(f"Thresholds: ΔAccel > {ACCEL_THRESHOLD} g / ΔGyro > {GYRO_THRESHOLD} °/s / ΔMag > {MAG_THRESHOLD} µT")
    print("Alert triggered when at least TWO thresholds are exceeded.")
    print("Press Ctrl+C to stop.\n")

    try:
        while True:
            shock_alert = check_shock_alert()

            if shock_alert is None:
                print("Waiting for initial data...")
            else:
                print(f"Acceleration: {shock_alert['accel']} g | "
                      f"Gyroscope: {shock_alert['gyro']} °/s | "
                      f"Magnetometer: {shock_alert['mag']} µT")

                if shock_alert["alert_triggered"]:
                    print(shock_alert["message"])
                else:
                    print("No shock detected.")

            print("-" * 50)
            time.sleep(1)

    except KeyboardInterrupt:
        print("\nStopped by user.")

