import time
import board
import busio
import smbus

# ============================
# I2C and LIS3MDL Sensor Setup
# ============================
LIS3MDL_ADDR = 0x1C
_alpha = 0.2
_filtered = {"x": 0, "y": 0, "z": 0}
_mx_offset = 0
_my_offset = 0
_mz_offset = 0

_i2c = None
_bus = None
_sensor_ready = False

def _read_axis(addr_low):
    low = _bus.read_byte_data(LIS3MDL_ADDR, addr_low)
    high = _bus.read_byte_data(LIS3MDL_ADDR, addr_low + 1)
    value = (high << 8) | low
    return value - 65536 if value > 32767 else value

# =====================
# Sensor Initialization
# =====================
try:
    _i2c = busio.I2C(board.SCL, board.SDA)
    _bus = smbus.SMBus(1)
    time.sleep(0.1)  # Give time to the sensor to power up

    who_am_i = _bus.read_byte_data(LIS3MDL_ADDR, 0x0F)
    if who_am_i != 0x3D:
        raise RuntimeError(f"LIS3MDL not detected. WHO_AM_I = {who_am_i:#X}")

    # Configure registers
    _bus.write_byte_data(LIS3MDL_ADDR, 0x20, 0b11110000)  # Temp compensation, Ultra-high performance, 80 Hz
    _bus.write_byte_data(LIS3MDL_ADDR, 0x21, 0b00000000)  # Full scale ±4 gauss
    _bus.write_byte_data(LIS3MDL_ADDR, 0x22, 0b00000000)  # Continuous-conversion mode
    _bus.write_byte_data(LIS3MDL_ADDR, 0x23, 0b00001100)  # Ultra-high performance on Z


    # Calibration
    samples = 500
    mx_sum, my_sum, mz_sum = 0, 0, 0
    for _ in range(samples):
        mx_sum += _read_axis(0x28)
        my_sum += _read_axis(0x2A)
        mz_sum += _read_axis(0x2C)
        time.sleep(0.01)

    _mx_offset = mx_sum / samples
    _my_offset = my_sum / samples
    _mz_offset = mz_sum / samples

    _sensor_ready = True

except Exception as e:
    print(f"LIS3MDL: Critical error during sensor initialization: {e}")
    _sensor_ready = False


def get_lis3mdl_data():
    """
    Return filtered and calibrated magnetic field data as a dict:
    {'x': float, 'y': float, 'z': float}
    or None if the sensor is not ready.
    """
    global _filtered

    if not _sensor_ready:
        return None

    try:
        raw_x = _read_axis(0x28) - _mx_offset
        raw_y = _read_axis(0x2A) - _my_offset
        raw_z = _read_axis(0x2C) - _mz_offset

        _filtered["x"] = _alpha * raw_x + (1 - _alpha) * _filtered["x"]
        _filtered["y"] = _alpha * raw_y + (1 - _alpha) * _filtered["y"]
        _filtered["z"] = _alpha * raw_z + (1 - _alpha) * _filtered["z"]

        return {
            "x": round(_filtered["x"]),
            "y": round(_filtered["y"]),
            "z": round(_filtered["z"]),
        }

    except Exception as e:
        print(f"LIS3MDL: Error reading sensor data: {e}")
        return None

# ================================
# Main test loop
# ================================
if __name__ == "__main__":
    print("\n--- Direct execution of LIS3MDL.py ---")
    print("This script reads filtered and calibrated magnetic field data continuously.")
    print("Press Ctrl+C to stop.")
    print("--------------------------------------\n")

    if not _sensor_ready:
        print("LIS3MDL: Cannot start continuous reading: sensor not initialized.")
    else:
        try:
            while True:
                data = get_lis3mdl_data()
                if data:
                    print(f"Magnetometer reading: X={data['x']} Y={data['y']} Z={data['z']}")
                else:
                    print("LIS3MDL: Sensor data reading failed.")
                time.sleep(1)  # Every seconds
        except KeyboardInterrupt:
            print("\nLIS3MDL: Continuous reading stopped by user.")
