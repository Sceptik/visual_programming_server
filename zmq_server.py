import zmq
import json
import matplotlib.pyplot as plt
import psycopg2
import numpy as np
import time

last_update_time = 0
update_interval = 20

conn = psycopg2.connect(dbname="visualprogrammingdb", host="localhost", user="postgres", password="postgres", port="5432")
cursor = conn.cursor()

context = zmq.Context()
socket = context.socket(zmq.REP)
socket.bind("tcp://*:2222")

print("Сервер запущен, ожидает клиента")

plt.ion()
fig, ax = plt.subplots(figsize=(10, 6))

scatter_plot = ax.scatter([], [], c=[], cmap='RdYlGn_r', s=50, alpha=0.8,
                          edgecolors='black', linewidth=0.5, vmin=0, vmax=1)
cbar = plt.colorbar(scatter_plot, ax=ax)
cbar.set_label('RSRP (дБм)')
cbar.set_ticks([0, 0.5, 1])
cbar.set_ticklabels(['-125 (плохо)', '-97.5', '-70 (отлично)'])

stats_text = ax.text(0.02, 0.98, '', transform=ax.transAxes,
                    verticalalignment='top', fontsize=10,
                    bbox=dict(boxstyle='round', facecolor='white', alpha=0.8))

ax.set_xlabel('Долгота')
ax.set_ylabel('Широта')
ax.set_title('Карта покрытия сети (градиент по RSRP)')
ax.grid(True, alpha=0.3)

while True:
    try:
        message_bytes = socket.recv()
        message_text = message_bytes.decode('utf-8').strip()
        
        if message_text:
            print(f"Получено сообщение длиной: {len(message_text)}")
            valid_objects = []
            for line in message_text.splitlines():
                line = line.strip()
                if not line:
                    continue
                    
                try:
                    obj = json.loads(line)
                    valid_objects.append(obj)
                except:
                    pass
            
            for obj in valid_objects:
                location = obj.get('location', {})
                network = obj.get('network', {})
                
                lat = location.get('output_latitude')
                lon = location.get('output_longitude')
                alt = location.get('output_altitude')
                timestamp = location.get('output_Current_time')
                
                cellID = network.get('cellID')
                pci = network.get('pci')
                rsrp = network.get('rsrp')
                bandwidth = network.get('band')
                
                try:
                    cursor.execute("SELECT timestamp FROM user_equipment ORDER BY id DESC LIMIT 1")
                    get_last_time = cursor.fetchone()
                    if get_last_time:
                        last_time = get_last_time[0]
                        if last_time <= timestamp:
                            cursor.execute(f"""INSERT INTO user_equipment 
                                        (cell_ID, pci, rsrp, bandwidth, Lat, Lon, Alt, timestamp) 
                                        values ({cellID}, {pci}, {rsrp}, {bandwidth}, {lat}, {lon}, {alt}, {timestamp})""") 
                            conn.commit()
                        else:
                            print("Данные уже в БД")
                    else:
                        cursor.execute(f"""INSERT INTO user_equipment 
                                    (cell_ID, pci, rsrp, bandwidth, Lat, Lon, Alt, timestamp) 
                                    values ({cellID}, {pci}, {rsrp}, {bandwidth}, {lat}, {lon}, {alt}, {timestamp})""") 
                        conn.commit()
                except Exception as db_err:
                    print(f"Ошибка БД: {db_err}")
                    conn.rollback()
            
            current_time = time.time()
            if current_time - last_update_time >= update_interval:
                cursor.execute("SELECT Lon, Lat, rsrp FROM user_equipment")
                data = cursor.fetchall()
                
                if data:
                    lons = [row[0] for row in data]
                    lats = [row[1] for row in data]
                    rsrp_values = [row[2] for row in data]
                    
                    rsrp_norm = []
                    for rsrp_val in rsrp_values:
                        norm_val = (rsrp_val + 140) / 90
                        norm_val = max(0, min(1, norm_val))
                        rsrp_norm.append(norm_val)
                    
                    scatter_plot.set_offsets(np.column_stack([lons, lats]))
                    scatter_plot.set_array(np.array(rsrp_norm))
                    
                    excellent = sum(1 for rsrp in rsrp_values if rsrp > -80)
                    good = sum(1 for rsrp in rsrp_values if rsrp > -100 and rsrp <= -80)
                    bad = sum(1 for rsrp in rsrp_values if rsrp <= -100)
                    
                    text_info = f"""Зеленый: RSRP > -80 - Отлично ({excellent})
                    Желтый: RSRP > -100 - Хорошо ({good})
                    Красный: RSRP < -100 - Плохо ({bad})
                    Всего точек: {len(data)}"""
                    
                    stats_text.set_text(text_info)
                    
                    if lons and lats:
                        ax.set_xlim(min(lons) - 0.001, max(lons) + 0.001)
                        ax.set_ylim(min(lats) - 0.001, max(lats) + 0.001)
                    
                    plt.draw()
                    plt.pause(0.1)
            
            socket.send_string("success")
            
    except KeyboardInterrupt:
        print("Сервер остановлен")
        break
    except Exception as e:
        print(f"Ошибка: {e}")
        try:
            socket.send_string("error")
        except:
            pass

cursor.close()
conn.close()