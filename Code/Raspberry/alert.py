import time
import json
from datetime import datetime
from alert_detector.alert_detector import check_all_alerts
import HSM
import os

active_alerts = {}

def get_alert(server_public_key):
    """
    Call this function regularly (e.g. every 1s).
    It updates the alerts state and returns the finalized alert payload
    if an alert ended since last call, else None.
    """
    global active_alerts

    alert_data = check_all_alerts()
    now = time.time()

    current_alert_types = set()
    if alert_data and "alerts" in alert_data:
        for alert in alert_data["alerts"]:
            alert_type = alert["type"]
            alert_msg = alert["message"]
            current_alert_types.add(alert_type)

            if alert_type not in active_alerts:
                active_alerts[alert_type] = {
                    "type": alert_type,
                    "message": alert_msg,
                    "start_time": now,
                    "data": alert_data
                }
            else:
                active_alerts[alert_type]["message"] = alert_msg
                active_alerts[alert_type]["data"] = alert_data

    # Check which alerts ended
    ended_alerts = [atype for atype in active_alerts if atype not in current_alert_types]

    for atype in ended_alerts:
        alert_payload = finalize_alert(active_alerts[atype], now, server_public_key)
        del active_alerts[atype]
        return alert_payload  # Return on first finalized alert

    return None


def finalize_alert(alert, end_time, server_public_key):
    duration = end_time - alert["start_time"]
    readable_start = datetime.fromtimestamp(alert["start_time"]).isoformat()
    readable_end = datetime.fromtimestamp(end_time).isoformat()

    sensor_data_clean = dict(alert["data"])  # shallow copy
    sensor_data_clean.pop("alerts", None)

    alert_summary = {
        "type": alert["type"],
        "message": alert["message"],
        "start_time": readable_start,
        "end_time": readable_end,
        "duration_seconds": round(duration, 2),
        **sensor_data_clean
    }


    encrypted = HSM.encrypt_data(json.dumps(alert_summary).encode(), server_public_key)

    final_payload = {
        "type": "alert",
        "timestamp": readable_end,
        **encrypted
    }


    save_backup(final_payload, final_payload["timestamp"])

    return final_payload


def save_backup(data, timestamp, folder="backup_json"):
    os.makedirs(folder, exist_ok=True)

    safe_timestamp = timestamp.replace(":", "-").replace(".", "-")

    filename = f"alert_{safe_timestamp}.json"
    path = os.path.join(folder, filename)

    try:
        with open(path, "w") as f:
            json.dump(data, f, indent=2)
    except Exception as e:
        print(f"Failed to save backup: {e}")


if __name__ == "__main__":
    try:
        while True:
            alert = get_alert()
            time.sleep(1)
    except KeyboardInterrupt:
        print("\nAlert monitoring stopped by user.")
