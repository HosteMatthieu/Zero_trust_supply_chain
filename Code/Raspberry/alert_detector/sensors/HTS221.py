import time
import board
import busio
import adafruit_hts221

# ====================================
# I2C and HTS221 Sensor Initialization
# ====================================
_i2c = None
_hts = None

try:
    _i2c = busio.I2C(board.SCL, board.SDA)
    _hts = adafruit_hts221.HTS221(_i2c)
except Exception as e:
    print(f"HTS221: Critical error during sensor initialization: {e}")
    _hts = None

def get_hts221_data():
    """
    Reads temperature and humidity data from the HTS221 sensor.
    Returns a dictionary {'temperature': float, 'humidity': float}
    or None if the sensor is unavailable or if a reading error occurs.
    """
    if _hts is None:
        # print("HTS221: Sensor not initialized or unavailable.")
        return None

    try:
        temperature = round(_hts.temperature, 2)
        humidity = round(_hts.relative_humidity, 2)
        return {"temperature": temperature, "humidity": humidity}
    except RuntimeError as e:
        print(f"HTS221: Sensor read error: {e}. Retrying on next request.")
        return None
    except Exception as e:
        print(f"HTS221: Unexpected error reading data: {e}")
        return None

# ===============================================
# Code executed ONLY if HTS221.py is run directly
# (not when it's imported as a module)
# ===============================================
if __name__ == "__main__":
    print("\n--- Direct execution of HTS221.py ---")
    print("This script reads the sensor and displays data continuously.")
    print("Press Ctrl+C to stop.")
    print("--------------------------------------\n")

    if _hts is None:
        print("HTS221: Cannot start continuous reading: sensor not initialized.")
    else:
        try:
            while True:
                data = get_hts221_data()
                if data:
                    print(f"Reading: Temperature = {data['temperature']:.2f} °C, Humidity = {data['humidity']:.2f} %RH")
                else:
                    print("HTS221: Sensor data reading failed.")
                time.sleep(1)  # Read every second
        except KeyboardInterrupt:
            print("\nHTS221: Continuous reading stopped by user.")
