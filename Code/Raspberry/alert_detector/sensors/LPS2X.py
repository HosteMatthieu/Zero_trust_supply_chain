import time
import board
import busio
import adafruit_lps2x

# ===================================
# IC2 and LPS2X Sensor Initialization
# ===================================

_i2c = None
_lps = None

try:
    _i2c = busio.I2C(board.SCL, board.SDA)
    _lps = adafruit_lps2x.LPS25(_i2c, address=0x5c)
except Exception as e:
    print(f"LPS2X: Critical error during sensor initialization: {e}")
    _lps = None

def get_lps2x_data():
    """
    Read pressur data from the LPS2X sensor.
    Return a dictionnary {'pressure': float}
    or None if the sensor is unavailable or if a reading error occurs.
    """

    if _lps is None:
        # print("LPS2X: Sensor not initialized or unavailable.")
        return None

    try:
        pressure = round(_lps.pressure, 2)
        temperature = round(_lps.temperature, 2)
        return {"pressure": pressure, "temperature": temperature}
    except RuntimeError as e:
        print(f"LPS2X: Sensor read error: {e}. Retrying on next request.")
        return None
    except Exception as e:
        print(f"LPS2X: Unexpected error reading data: {e}")
        return None

# ==============================================
# Code executed ONLY if LPS2X.py is run directly
# (not when it's imported as a module)
# ==============================================
if __name__ == "__main__":
    print("\n--- Direct execution of LPS2X.py ---")
    print("This script reads the sensor and displays data continuously.")
    print("Press Ctrl+C to stop.")
    print("--------------------------------------\n")

    if _lps is None:
        print("LPS2X: Cannot start continuous reading: sensor not initialized.")
    else:
        try:
            while True:
                data = get_lps2x_data()
                if data:
                    print(f"Reading: Pressure = {data['pressure']:.2f} hPa, Temperature = {data['temperature']:.2f} °C")
                else:
                    print("LPS2X: Sensor data reading failed.")
                time.sleep(1) # Read every seconds
        except KeyboardInterrupt: print("\nLPS2X: Continuous reading stopped by user.")
