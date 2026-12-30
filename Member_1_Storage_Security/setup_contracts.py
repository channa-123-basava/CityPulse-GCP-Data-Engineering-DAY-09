import json
from pathlib import Path
def obj(**fields):
    return dict(type='object',required=list(fields),properties=fields)
def num(a,b):
    return dict(type='number',minimum=a,maximum=b)
key=dict(type='string',pattern='^[A-Za-z0-9_-]+$')
ts=dict(type='string',format='date-time')
common=dict(event_id=key,event_time=ts,schema_version={'enum':['1.0']})
gps=dict(trip_id=key,vehicle_id=key,device_id=key,latitude=num(-90,90),longitude=num(-180,180),
         speed_kmph=num(0,200),heading=num(0,359))
states='BOOKED DRIVER_ASSIGNED ARRIVED STARTED COMPLETED CANCELLED'.split()
trip=dict(trip_id=key,vehicle_id=key,driver_id=key,pickup_zone=key,trip_status=dict(enum=states),
          source_sequence=dict(type='integer',minimum=0))
payment=dict(trip_id=key,payment_id=key,payment_time=ts,amount=num(0,1000000),payment_status=key,
             payment_method=key,transaction_reference=key)
def save(name,rule):
    Path('contracts',name+'.json').write_text(json.dumps(rule,indent=2))
save('gps_batch',obj(**common,**gps))
for name,fields in [('GPS',gps),('TRIP',trip),('PAYMENT',payment)]:
    save(name,obj(**common,publish_time=ts,event_type={'enum':[name]},payload=obj(**fields)))
