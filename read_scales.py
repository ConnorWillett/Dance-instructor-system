import serial
import threading
import time
from datetime import datetime
import os

BAUD_RATE = 115200

def log_port(port, mode):
    # Sanitize port name (e.g., COM3 -> COM3) for the filename
    safe_port_name = port.replace("/", "_").replace("\\", "_").replace(":", "")
    filename = f"{safe_port_name}_data.csv"
    
    # Remove the old CSV file if it exists before creating a new one
    if os.path.exists(filename):
        try:
            os.remove(filename)
            print(f"Removed old data file: {filename}")
        except Exception as e:
            print(f"Could not remove {filename}: {e}")
    
    # Header: Logger_Time is PC time, Device_Time is from Gage
    header = "Logger_Time,Device_Time,Reading\n"
    
    print(f"Starting log on {port} ({mode}) -> {filename}")
    
    try:
        # Create file and write header
        with open(filename, "w") as f:
            f.write(header)
            
        ser = serial.Serial(port, BAUD_RATE, timeout=1)
        
        while True:
            if ser.in_waiting:
                line = ser.readline().decode('utf-8', errors='ignore').strip()
                if line and "WAITING" not in line:
                    # Current PC time for synchronization
                    timestamp = datetime.now().strftime("%H:%M:%S.%f")[:-3]
                    with open(filename, "a") as f:
                        # Strip any stray newlines from the device line
                        clean = line.replace('\r', '').replace('\n', '')
                        f.write(f"{timestamp},{clean}\n")
                        f.flush() 
    except Exception as e:
        print(f"Error on {port}: {e}")

def main():
    print("--- Hand Gage Logger Started ---")
    
    # Read the synced ports from the text file
    if not os.path.exists("synced_ports.txt"):
        print("Error: 'synced_ports.txt' not found. Please run sync_hand.py first.")
        return

    with open("synced_ports.txt", "r") as f:
        ports = [line.strip() for line in f if line.strip()]

    if not ports:
        print("No synced ports found in 'synced_ports.txt'. Run sync_hand.py again.")
        return

    print(f"Found {len(ports)} synced ports to log: {', '.join(ports)}")

    threads = []
    for i, port in enumerate(ports):
        # Determine mode: First device found is MULTI, others are SINGLE
        mode = "MULTI" if i == 0 else "SINGLE"
        
        t = threading.Thread(target=log_port, args=(port, mode))
        t.daemon = True
        t.start()
        threads.append(t)

    try:
        while True: 
            time.sleep(1)
    except KeyboardInterrupt:
        print("\nLogging stopped.")

if __name__ == "__main__":
    main()