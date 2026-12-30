from datetime import datetime,timedelta
from pathlib import Path
import csv,json

def stamp(t):
    return t.isoformat()+'Z'

def generate(folder):
    folder.mkdir(parents=True,exist_ok=True)
    zones=['North','Central','South','East','West']
    def table(name,fields,rows):
        with (folder/(name+'.csv')).open('w',newline='') as f:
            w=csv.writer(f)
            w.writerow(fields.split())
            w.writerows(rows)
    table('vehicles','vehicle_id vehicle_type capacity service_zone active_flag',
          ((f'V{i}', ['Mini','Sedan','SUV'][i%3],[4,4,6][i%3],zones[i%5],1) for i in range(1000)))
    table('drivers','driver_id driver_type home_zone active_flag',
          ((f'D{i}', ['Partner','Staff'][i%2],zones[i%5],1) for i in range(1000)))
    trips,pay,gps,inc,events=[],[],[],[],[]
    for i in range(25000):
        v=i%1000
        t=datetime(2026,12,21)+timedelta(minutes=120*(i//1000)+v%60)
        def at(m): return stamp(t+timedelta(minutes=m))
        tid,vid,did=f'T{i}',f'V{v}',f'D{v}'
        cancel=i%10==9
        start=5+i%7
        end=start+12+i%20
        fare=0 if cancel else 100+2*(i%150)
        zone=zones[v%5]
        status='CANCELLED' if cancel else 'COMPLETED'
        trips.append([tid,f'B{i}',f'R{i%8000}',did,vid,zone,zones[(v+1)%5],at(0),
                      '' if cancel else at(start),'' if cancel else at(end),status,fare,['Web','App','Phone'][i%3]])
        def emit(key,kind,m,data,delay=0):
            events.append(dict(event_id=key,event_type=kind,event_time=at(m),publish_time=at(m+delay),
                               schema_version='1.0',payload=data))
        states=[('BOOKED',0),('DRIVER_ASSIGNED',1)]
        states+= [('CANCELLED',3)] if cancel else [('ARRIVED',4),('STARTED',start),('COMPLETED',end)]
        for seq,(state,m) in enumerate(states):
            emit(f'S{i}-{seq}','TRIP',m,dict(trip_id=tid,vehicle_id=vid,driver_id=did,
                 pickup_zone=zone,trip_status=state,source_sequence=seq),35 if i==1 and seq==1 else 0)
        for k in range(2):
            n=i*2+k
            data=dict(trip_id=tid,vehicle_id=vid,latitude=91 if n==0 else round(12.9+v/10000+k*.001,4),
                      longitude=-182 if n==1 else round(77.5+v/10000,4),
                      speed_kmph=-1 if n==2 else 10+n%60,heading=n%360,device_id=f'GPS{v}')
            row=dict(event_id=f'G{n}',event_time=at(k+1),schema_version='1.0',**data)
            gps.append(row)
            emit(f'G{n}','GPS',k+1,data,30 if n%1000==5 else 0)
        if not cancel and i!=2:
            amt=fare//2 if i==3 else fare+10 if i==4 else fare
            pay.append([f'P{i}',tid,at(end+1),amt,'SUCCESS','UPI' if i%2 else 'CARD',f'REF{i}'])
        if i%25 in (0,1):
            inc.append([f'I{i}',tid,at(2),'Delay',['LOW','HIGH','MEDIUM'][i%3],
                        'OPEN' if i%4==0 else 'RESOLVED','' if i%4==0 else at(7+i%12)])
    pay.extend([pay[0].copy(),['PX','T99999',at(8),250,'SUCCESS','CARD','REFX']])
    names='payment_id trip_id payment_time amount payment_status payment_method transaction_reference'
    for p in pay:
        events.append(dict(event_id='E'+p[0],event_type='PAYMENT',event_time=p[2],publish_time=p[2],
                           schema_version='1.0',payload=dict(zip(names.split(),p))))
    gps.append(gps[8])
    events.append(next(e for e in events if e['event_id']=='G8'))
    events.sort(key=lambda e:e['publish_time'])
    table('payments',names,pay)
    table('trips','trip_id booking_id rider_id driver_id vehicle_id pickup_zone drop_zone booking_time trip_start_time trip_end_time trip_status expected_fare booking_channel',trips)
    table('service_incidents','incident_id trip_id incident_time incident_type severity resolution_status resolution_time',inc)
    for name,rows in [('gps_events',gps),('stream_events',events)]:
        with (folder/(name+'.json')).open('w') as f:
            for row in rows:
                print(json.dumps(row,separators=(',',':')),file=f)

if __name__=='__main__':
    target=Path('incoming')
    if target.exists(): raise SystemExit('Move existing incoming folder first.')
    generate(target)
