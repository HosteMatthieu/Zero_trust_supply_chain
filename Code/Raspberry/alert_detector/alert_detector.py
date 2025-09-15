import time
import alert_detector.temperature_alert as temperature_alert
import alert_detector.humidity_alert as humidity_alert
import alert_detector.pressure_alert as pressure_alert
import alert_detector.shock_alert as shock_alert

def check_all_alerts():
    alerts = []

    # Read all sensors
    temp = temperature_alert.check_temperature_alert()
    hum = humidity_alert.check_humidity_alert()
    pres = pressure_alert.check_pressure_alert()
    shock = shock_alert.check_shock_alert()

    # Prepare the snesor data separately
    sensors_data = {
        "temperature": temp.get("temperature") if temp else None,
        "humidity": hum.get("humidity") if hum else None,
        "pressure": pres.get("pressure") if pres else None,
        "acceleration": shock.get("accel") if shock else None,
        "gyroscope": shock.get("gyro") if shock else None,
        "magnetometer": shock.get("mag") if shock else None,
    }

    #Prepare alert data dict
    alert_data = {
        "sensors_data": sensors_data,
        "alerts": []
    }

    # Add alerts if detected
    if temp and temp.get("alert_temp_detected"):
        alert_data["alerts"].append({
            "type": "Temperature Alert",
            "message": temp.get("message_alert_temp", "Temperature alert detected")
        })

    if hum and hum.get("alert_humidity_detected"):
        alert_data["alerts"].append({
            "type": "Humidity Alert",
            "message": hum.get("message_alert_humidity", "Humidity alert detected")
        })

    if pres and pres.get("alert_pressure_detected"):
        alert_data["alerts"].append({
            "type": "Pressure Alert",
            "message": pres.get("message_alert_pressure", "Pressure alert detected")
        })

    if shock and shock.get("alert_triggered"):
        alert_data["alerts"].append({
            "type": "Shock Alert",
            "message": shock.get("message", "Shock alert detected")
        })

    return alert_data if alert_data["alerts"] else None

if __name__ == "__main__":
    import time

    print("\n--- ALL SENSOR ALERTS MONITORING ---")
    print("Press Ctrl+C to stop.\n")

    try:
        while True:
            alert_info = check_all_alerts()

            if alert_info:
                print("!!! ALERT DETECTED !!!")
                for entry in alert_info["alerts"]:
                    print(f"{entry['type']}: {entry['message']}")

                print("--- Full Sensor Data ---")
                sensor_data = alert_info["sensor_data"]
                print(f"Temperature: {sensor_data['temperature']} °C")
                print(f"Humidity: {sensor_data['humidity']} %")
                print(f"Pressure: {sensor_data['pressure']} hPa")
                print(f"Acceleration: {sensor_data['acceleration']}")
                print(f"Gyroscope: {sensor_data['gyroscope']}")
                print(f"Magnetometer: {sensor_data['magnetometer']}")
            else:
                print("No alerts detected.")

            print("-" * 60)
            time.sleep(1)

    except KeyboardInterrupt:
        print("\nMonitoring stopped by user.")

