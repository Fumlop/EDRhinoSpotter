"""
Simple server for collecting Elite Dangerous surface mining deposits data,
storing it in a SQLite database.
"""
import datetime

import fastapi
import sqlalchemy

import deposits_orm
import deposits_util


app = fastapi.FastAPI()

REQUIRED_FIELDS = (
    'system',
    'body',
    'location',
    'material',
    'rigs',
    'latitude',
    'longitude',
    'amount',
    'density',
    'depleted',
    'depleted_at',
    'marked_at',
    'commander',
)

    
def verify_deposit_data(data, index):
    """
    Simply verifies all expected fields are present in the posted data
    """
    missing_fields = [ ]
    
    for field in REQUIRED_FIELDS:
        if field not in data:
            missing_fields.append(field)
            
    if missing_fields:
        fields_str = ', '.join(missing_fields)
        return (False, f'Entry index {index} is missing required fields: {fields_str}')
    
    return (True, '')
    

@app.post("/submit")
def submit(data: dict):
    """
    Method exposed to HTTP post calls using FastAPI
    """
    access_key = data.get('access_key')
    
    if not access_key:
        raise fastapi.HTTPException(status_code=401, detail="Missing required field: access_key")
    
    session = deposits_orm.get_db_session()
    
    # Verify access key
    statement = sqlalchemy.select(deposits_orm.Commander).where(deposits_orm.Commander.access_key == access_key)
    try:
        commander = session.scalars(statement).one()
    except:
        commander = None

    if not commander:
        raise fastapi.HTTPException(status_code=401, detail="Invalid access key")
    
    deposits = data.get('deposits')

    if deposits == None:
        raise fastapi.HTTPException(status_code=400, detail="Missing required field: deposits")
    
    # Iterate over deposits
    c = 0
    
    for entry in data['deposits']:
        verified, msg = verify_deposit_data(entry, c)

        if not verified:
            raise fastapi.HTTPException(status_code=400, detail=msg)
        
        # Looks good, so let's go
        deposit = deposits_orm.Deposit()
        
        deposit.system = deposits_util.get_or_add_deposit_system(entry['system'])
        deposit.body = deposits_util.get_or_add_deposit_body(entry['body'])
        deposit.material = deposits_util.get_or_add_deposit_material(entry['material'])
        deposit.commander = commander
        
        deposit.location = entry['location']
        deposit.latitude = entry['latitude']
        deposit.longitude = entry['longitude']
        deposit.rigs = entry['rigs']
    
        deposit.density = deposits_util.get_deposit_density_by_name(entry['density'])
        deposit.amount = deposits_util.get_deposit_amount_by_name(entry['amount'])
        deposit.depleted = entry['depleted']
        
        time_val = entry['depleted_at']
        if time_val:
            timestamp = datetime.datetime.fromisoformat(time_val).astimezone(datetime.timezone.utc)
            deposit.depleted_time = timestamp

        time_val = entry['marked_at']
        if time_val:
            timestamp = datetime.datetime.fromisoformat(time_val).astimezone(datetime.timezone.utc)
            deposit.marked_time = timestamp
            
        deposit.uploaded_time = datetime.datetime.now().astimezone(datetime.timezone.utc)            
        deposit.import_state = deposits_util.get_deposit_import_state_by_name('pending')
        
        session.add(deposit)

        time_str = datetime.datetime.now().strftime('%Y-%m-%d %I:%M %p')
        print(f'          Deposit: {time_str}, {deposit.body.name}, {deposit.material.name}, CMDR: {commander.name}')
        c += 1
   
    session.commit()

    return {"status": "ok"}
