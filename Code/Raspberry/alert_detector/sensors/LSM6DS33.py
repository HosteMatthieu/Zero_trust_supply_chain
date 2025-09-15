import time
import board
import busio
import smbus

# ==========================
# I2C / SMBus Initialisation
# ==========================
_i2c = busio.I2C(board.SCL, board.SDA)
_bus = smbus.SMBus(1)

# =============================
# LSM6DS33 Register Definitions
# =============================
LSM6_ADDR = 0x6A
WHO_AM_I = 0x0F
CTRL1_XL = 0x10
CTRL2_G = 0x11
CTRL3_C = 0x12
OUTX_L_G = 0x22
OUTX_L_XL = 0x28

ACC_SCALE = 2.0 / 32768     # For ±2g
GYRO_SCALE = 250.0 / 32768  # For ±250 dps

_lsm6_available = False
gx_offset = gy_offset = gz_offset = 0

# =======================
# LSM6DS33 Initialization
# =======================
try:
    whoami = _bus.read_byte_data(LSM6_ADDR, WHO_AM_I)
    if whoami not in [0x6A, 0x6C, 0x68]:
        raise RuntimeError(f"Unexpected WHO_AM_I: {hex(whoami)}")

    _bus.write_byte_data(LSM6_ADDR, CTRL1_XL, 0x40)  # 104 Hz, ±2g
    _bus.write_byte_data(LSM6_ADDR, CTRL2_G, 0x40)   # 104 Hz, ±250 dps
    _bus.write_byte_data(LSM6_ADDR, CTRL3_C, 0x04)   # BDU enable
    time.sleep(0.1)

    _lsm6_available = True

    # =====================
    # Gyroscope Calibration
    # =====================
    samples = 500
    for _ in range(samples):
        gx, gy, gz = [val * GYRO_SCALE for val in 
                      [(((_bus.read_byte_data(LSM6_ADDR, OUTX_L_G + i + 1) << 8) |
                         _bus.read_byte_data(LSM6_ADDR, OUTX_L_G + i)) - 65536
                        if ((_bus.read_byte_data(LSM6_ADDR, OUTX_L_G + i + 1) << 8) |
                            _bus.read_byte_data(LSM6_ADDR, OUTX_L_G + i)) > 32767
                        else ((_bus.read_byte_data(LSM6_ADDR, OUTX_L_G + i + 1) << 8) |
                              _bus.read_byte_data(LSM6_ADDR, OUTX_L_G + i)))
                       for i in [0, 2, 4]]]
        gx_offset += gx
        gy_offset += gy
        gz_offset += gz
        time.sleep(0.01)
    gx_offset /= samples
    gy_offset /= samples
    gz_offset /= samples

except Exception as e:
    print(f"LSM6DS33: Critical error during sensor initialization: {e}")
    _lsm6_available = False

# =============
# Read Function
# =============
def get_lsm6_data():
    """
    Read accelerometer and gyroscope data from LSM6DS33.
    Returns a dictionary:
    {'accel': {'x': float, 'y': float, 'z': float},
     'gyro': {'x': float, 'y': float, 'z': float}}
    or None if sensor not available.
    """
    if not _lsm6_available:
        return None

    try:
        def read_axes(start_addr, scale):
            raw = _bus.read_i2c_block_data(LSM6_ADDR, start_addr, 6)
            def twos(val): return val - 65536 if val > 32767 else val
            x = twos((raw[1] << 8) | raw[0]) * scale
            y = twos((raw[3] << 8) | raw[2]) * scale
            z = twos((raw[5] << 8) | raw[4]) * scale
            return x, y, z

        ax, ay, az = read_axes(OUTX_L_XL, ACC_SCALE)
        gx, gy, gz = read_axes(OUTX_L_G, GYRO_SCALE)
        gx -= gx_offset
        gy -= gy_offset
        gz -= gz_offset

        return {
            "accel": {"x": round(ax, 3), "y": round(ay, 3), "z": round(az, 3)},
            "gyro": {"x": round(gx, 2), "y": round(gy, 2), "z": round(gz, 2)}
        }
    except Exception as e:
        print(f"LSM6DS33: Error reading data: {e}")
        return None

# ====================
# Test if run directly
# ====================
if __name__ == "__main__":
    print("\n--- Direct execution of LSM6DS33.py ---")
    print("This script reads the sensor and displays data continuously.")
    print("Press Ctrl+C to stop.")
    print("--------------------------------------\n")

    if not _lsm6_available:
        print("LSM6DS33: Cannot start continuous reading: sensor not initialized.")
    else:
        try:
            while True:
                data = get_lsm6_data()
                if data:
                    a = data["accel"]
                    g = data["gyro"]
                    print(f"Accel (g): X={a['x']} Y={a['y']} Z={a['z']} | Gyro (°/s): X={g['x']} Y={g['y']} Z={g['z']}")
                else:
                    print("LSM6DS33: Sensor data reading failed.")
                time.sleep(1)
        except KeyboardInterrupt:
            print("\nLSM6DS33: Continuous reading stopped by user.")
