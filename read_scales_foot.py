import serial
import serial.tools.list_ports
import time
import threading

BAUD_RATE = 115200
OUTPUT_FILES = {
    "LEFT_FOOT": "left_foot_data.csv",
    "RIGHT_FOOT": "right_foot_data.csv"
}

def handle_device(port, dev_type):
    """Opens the port and logs data to CSV."""
    try:
        ser = serial.Serial(port, BAUD_RATE, timeout=1)
        print(f"Logging started for {dev_type} on {port}...")
        
        with open(OUTPUT_FILES[dev_type], "w") as f:
            # Write Header
            f.write("Time, FSR1, FSR2, FSR3, FSR4\n")
            while True:
                if ser.in_waiting:
                    line = ser.readline().decode('utf-8', errors='ignore').strip()
                    if line:
                        f.write(f"{line}\n")
                        f.flush()
    except Exception as e:
        print(f"Error on {dev_type}: {e}")

def start_logging():
    ports = {}
    
    # Read the ports found by the sync script
    try:
        with open("ports.txt", "r") as f:
            for line in f:
                if ":" in line:
                    dev, port = line.strip().split(":")
                    ports[dev] = port
    except FileNotFoundError:
        print("Error: ports.txt not found. Run synce_foot.py first!")
        return

    threads = []
    for dev_type, port in ports.items():
        t = threading.Thread(target=handle_device, args=(port, dev_type))
        t.daemon = True
        t.start()
        threads.append(t)

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("Closing Logger...")

if __name__ == "__main__":
    start_logging()