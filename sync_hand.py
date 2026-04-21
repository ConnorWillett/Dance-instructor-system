import serial
import serial.tools.list_ports
import time
import os

BAUD_RATE = 115200

def sync_devices():
    print("--- Hand Gage Synchronizer ---")
    ports = serial.tools.list_ports.comports()
    
    if not ports:
        print("No ports found. Check your USB connections.")
        return

    synced_ports = []

    for port_info in ports:
        port = port_info.device
        try:
            # Short timeout so we don't get stuck on a non-gage port
            ser = serial.Serial(port, BAUD_RATE, timeout=0.5)
            print(f"Checking {port}...", end=" ", flush=True)
            
            # 1. Clear the buffer to make sure we aren't reading old data
            ser.reset_input_buffer()
            
            # 2. Give it a few attempts to hear the gage
            found = False
            start_check = time.time()
           # 2. Give it a few attempts to hear the gage
            found = False
            start_check = time.time()
            while (time.time() - start_check) < 3.0: # 3 second window per port
                if ser.in_waiting:
                    line = ser.readline().decode('utf-8', errors='ignore').strip()
                    
                    if "WAITING_FOR_SYNC" in line:
                        # NEW: Ignore the foot sensors so synce_foot.py can grab them later
                        if "LEFT" in line or "RIGHT" in line:
                            break # Break the while loop, move to the next port
                            
                        current_time = int(time.time())
                        # Send the sync command
                        ser.write(f"SYNC:{current_time}\n".encode())
                        print(f" [!] Sync sent! (Time: {current_time})")
                        synced_ports.append(port)
                        found = True
                        break
            
            if not found:
                print("No sync request heard.")
                
            ser.close()
        except Exception as e:
            print(f"Error: {e}")

    print(f"\n--- Sync Summary ---")
    print(f"Successfully Synced: {len(synced_ports)} devices ({', '.join(synced_ports)})")
    
    # Save the successfully synced ports to a file for the logging script
    with open("synced_ports.txt", "w") as f:
        for p in synced_ports:
            f.write(f"{p}\n")
    print("Saved synced ports to 'synced_ports.txt'.")

    if len(synced_ports) < len(ports):
        print("Tip: If some devices missed sync, try hitting the 'Reset' button on the gages right after starting this script.")

if __name__ == "__main__":
    sync_devices()