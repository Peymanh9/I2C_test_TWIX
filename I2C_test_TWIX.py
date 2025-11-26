import os
import sys
import time
from aardvark_py import *
from array import array

# --- WINDOWS FIX ---
# Force Python to accept DLLs from the current directory
if sys.platform == 'win32' and hasattr(os, 'add_dll_directory'):
    os.add_dll_directory(os.getcwd())
# -------------------

# ================= CONFIGURATION =================
PORT = 0                # Aardvark Port
I2C_ADDR = 0x40         # I2C Address (0x40 for App, 0x51 for Bootloader)
BITRATE = 100           # 100 kHz

# ================= COMMANDS =================
COMMANDS = [
    {"name": "Get FW Version",       "cmd": 0x03, "type": "version"},
    {"name": "Get FW Version_PATCH", "cmd": 0x04, "type": "version"},
    {"name": "Get API Version",      "cmd": 0x01, "type": "version"},
    {"name": "Get Temp T1, T0",      "cmd": 0x20, "type": "temp"},
    {"name": "Get Temp T3, T2",      "cmd": 0x21, "type": "temp"},
    {"name": "Get Vamp Voltage",     "cmd": 0x30, "type": "voltage"},
    {"name": "Get Vstor Voltage",    "cmd": 0x31, "type": "voltage"},
    {"name": "Get Vaon Voltage",     "cmd": 0x32, "type": "voltage"},
    {"name": "Get Vpri Voltage",     "cmd": 0x36, "type": "voltage"},
    {"name": "Get Status",           "cmd": 0x40, "type": "status"},
    {"name": "Get PSU Derating",     "cmd": 0x42, "type": "percent"},
    {"name": "Get Power (800ms)",    "cmd": 0x50, "type": "power"},
    {"name": "Get Power (6ms)",      "cmd": 0x51, "type": "power"},
]

# ================= FUNCTIONS =================
def calculate_checksum(data_list):
    total = sum(data_list) & 0xFF
    if total == 0: return 0
    return (0x100 - total) & 0xFF

def decode_response(cmd_info, data):
    # Reconstruct 16-bit word (MSB first)
    val1 = data[0]
    val2 = data[1]
    val16 = (val1 << 8) | val2
    
    if cmd_info["type"] == "version":
        return f"v{val1}.{val2}"
    elif cmd_info["type"] == "temp":
        t_high = f"{val1}°C" if val1 != 0xFF else "N/A"
        t_low  = f"{val2}°C" if val2 != 0xFF else "N/A"
        return f"High: {t_high}, Low: {t_low}"
    elif cmd_info["type"] == "voltage":
        return f"{val16} V"
    elif cmd_info["type"] == "status":
        return f"Flags: 0x{val1:02X} (Bin: {bin(val1)})"
    elif cmd_info["type"] == "percent":
        return f"{val2} %"
    elif cmd_info["type"] == "power":
        return f"{val16} W"
    return f"Raw: {hex(val1)} {hex(val2)}"

def main():
    # 1. Connection
    handle = aa_open(PORT)
    if handle <= 0:
        print("CRITICAL ERROR: Unable to open Aardvark.")
        sys.exit(1)

    aa_configure(handle, AA_CONFIG_SPI_I2C)
    aa_i2c_pullup(handle, AA_I2C_PULLUP_BOTH)
    aa_i2c_bitrate(handle, BITRATE)
    
    print(f"--- STARTING DIAGNOSTIC (Addr: 0x{I2C_ADDR:02X}) ---\n")

    # 2. Loop over commands
    for item in COMMANDS:
        # Command Preparation
        cmd_payload = [0xA5, item["cmd"], 0x00]
        cmd_payload.append(calculate_checksum(cmd_payload))
        
        data_out = array('B', cmd_payload)
        
        # SEND
        count_w = aa_i2c_write(handle, I2C_ADDR, AA_I2C_NO_FLAGS, data_out)
        
        if count_w < 0:
            print(f"❌ {item['name']:<20}: WRITE ERROR ({aa_status_string(count_w)})")
            # If write error, skip reading to avoid crash
            continue
        elif count_w == 0:
            print(f"❌ {item['name']:<20}: NACK (Address 0x{I2C_ADDR:02X} not responding)")
            continue

        # Pause for STM32
        time.sleep(0.02)
        
        # READ (5 bytes expected)
        # Initialize clean buffer
        data_in = array('B', [0]*5)
        count_r, data_in = aa_i2c_read(handle, I2C_ADDR, AA_I2C_NO_FLAGS, 5)
        
        # Check return
        if count_r < 0:
             print(f"❌ {item['name']:<20}: READ ERROR ({aa_status_string(count_r)})")
             continue
        
        # Safe conversion
        if isinstance(data_in, int):
             # This handles the library bug returning an int instead of data on error
             print(f"⚠️ {item['name']:<20}: Internal library error (data is int: {data_in})")
             continue
             
        # Convert to standard Python list
        resp = list(data_in)
        
        # Check length
        if len(resp) < 5:
             print(f"❌ {item['name']:<20}: Response too short ({len(resp)} bytes)")
             continue

        # Decoding
        if resp[0] == 0xA5 and resp[1] == item["cmd"]:
            calc_crc = calculate_checksum(resp[0:4])
            if calc_crc == resp[4]:
                val_str = decode_response(item, resp[2:4])
                print(f"✅ {item['name']:<20}: {val_str}")
            else:
                print(f"⚠️ {item['name']:<20}: Checksum Error (Recv: {hex(resp[4])}, Exp: {hex(calc_crc)})")
        else:
             print(f"❌ {item['name']:<20}: Protocol Error (Header/Cmd mismatch: {hex(resp[0])}/{hex(resp[1])})")

    # 3. Close
    aa_close(handle)
    print("\n--- END OF TEST ---")

if __name__ == "__main__":
    main()