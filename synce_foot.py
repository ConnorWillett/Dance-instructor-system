import serial
import serial.tools.list_ports
import time

# Configuration
BAUD_RATE = 115200
REQUIRED_DEVICES = ["LEFT_FOOT", "RIGHT_FOOT"]

def perform_system_sync():
    synced_connections = {} 
    print("--- Phase 1: Foot Sensor Synchronization ---")
    
    while len(synced_connections) < len(REQUIRED_DEVICES):
        ports = serial.tools.list_ports.comports()
        
        for port_info in ports:
            port = port_info.device
            if any(conn == port for conn in synced_connections.values()):
                continue
                
            try:
                # Open port to send sync signal
                ser = serial.Serial(port, BAUD_RATE, timeout=2)
                time.sleep(1) 
                
                if ser.in_waiting:
                    line = ser.readline().decode('utf-8', errors='ignore').strip()
                    device_type = None
                    
                    if "WAITING_FOR_SYNC" in line:
                        if "LEFT" in line: device_type = "LEFT_FOOT"
                        elif "RIGHT" in line: device_type = "RIGHT_FOOT"
                    
                    if device_type and device_type not in synced_connections:
                        current_time = int(time.time())
                        ser.write(f"SYNC:{current_time}\n".encode())
                        print(f"[OK] {device_type} synced on {port}")
                        synced_connections[device_type] = port # Store the port string, not the object
                        ser.close() # Close so the logger can open it later
                    else:
                        ser.close()
            except Exception:
                continue
        
        if len(synced_connections) < len(REQUIRED_DEVICES):
            print(f"Waiting for devices... ({len(synced_connections)}/{len(REQUIRED_DEVICES)})")
            time.sleep(2)
            
    print("\nSynchronization Complete.")
    for dev, p in synced_connections.items():
        print(f"{dev} is on {p}")
    return synced_connections

if __name__ == "__main__":
    ports_found = perform_system_sync()
    
    # Save the ports so the logger can find them
    with open("ports.txt", "w") as f:
        for dev, p in ports_found.items():
            f.write(f"{dev}:{p}\n")
    print("Ports saved to ports.txt")