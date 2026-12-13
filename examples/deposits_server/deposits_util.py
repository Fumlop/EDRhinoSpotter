"""

"""

# Python std lib
import uuid

import sqlalchemy as sa

import deposits_orm

_data_cache = { }


### FUNCTIONS ###

def _run_query(session, statement, cache=None, obj_name=None):
    global _data_cache

    if cache and obj_name:
        c_dict = _data_cache.get(cache)

        if not c_dict:
            c_dict = { }
            _data_cache[cache] = c_dict

        obj = _data_cache[cache].get(obj_name)

        if obj:
            return obj

    try:
        obj = session.scalars(statement).one()

        if cache and obj_name:
            _data_cache[cache][obj_name] = obj

    except sa.exc.NoResultFound:
        obj = None

    return obj


def get_or_add_deposit_system(name):
    session = deposits_orm.get_db_session()
    statement = sa.select(deposits_orm.System).where(deposits_orm.System.name == name)
    obj = _run_query(session, statement, cache='deposit_systems', obj_name=name)

    if not obj:
        #print(f'    Adding new deposit system: "{name}"')
        obj = deposits_orm.System(name=name)
        session.add(obj)

        if not _data_cache.get('deposit_systems'):
            _data_cache['deposit_systems'] = { }

        _data_cache['deposit_systems'][name] = obj

    return obj


def get_or_add_deposit_body(name):
    session = deposits_orm.get_db_session()
    statement = sa.select(deposits_orm.Body).where(deposits_orm.Body.name == name)
    obj = _run_query(session, statement, cache='deposit_bodies', obj_name=name)

    if not obj:
        #print(f'    Adding new deposit body: "{name}"')
        obj = deposits_orm.Body(name=name)
        session.add(obj)

        if not _data_cache.get('deposit_bodies'):
            _data_cache['deposit_bodies'] = { }

        _data_cache['deposit_bodies'][name] = obj

    return obj


def get_or_add_deposit_material(name):
    session = deposits_orm.get_db_session()
    statement = sa.select(deposits_orm.Material).where(deposits_orm.Material.name == name)
    obj = _run_query(session, statement, cache='deposit_materials', obj_name=name)

    if not obj:
        #print(f'    Adding new deposit material: "{name}"')
        obj = deposits_orm.Material(name=name)
        session.add(obj)

        if not _data_cache.get('deposit_materials'):
            _data_cache['deposit_materials'] = { }

        _data_cache['deposit_materials'][name] = obj

    return obj


def get_or_add_deposit_commander(name):
    session = deposits_orm.get_db_session()
    statement = sa.select(deposits_orm.Commander).where(deposits_orm.Commander.name == name)
    obj = _run_query(session, statement, cache='deposit_commanders', obj_name=name)

    if not obj:
        #print(f'    Adding new deposit commander: "{name}"')
        
        # Generate unique access key for this commander
        access_key = uuid.uuid4().hex
        
        obj = deposits_orm.Commander(name=name, access_key=access_key, active=True)
        session.add(obj)

        if not _data_cache.get('deposit_commanders'):
            _data_cache['deposit_commanders'] = { }

        _data_cache['deposit_commanders'][name] = obj

    return obj


def get_deposit_amount_by_name(name):
    session = deposits_orm.get_db_session()
    statement = sa.select(deposits_orm.Amount).where(deposits_orm.Amount.name == name)
    result = _run_query(session, statement, cache='deposit_amounts', obj_name=name)

    return result


#def get_deposit_level_by_name(name):
    #session = db_core.get_db_session()
    #statement = sa.select(db_core.DepositLevel).where(db_core.DepositLevel.name == name)
    #result = _run_query(session, statement, cache='deposit_levels', obj_name=name)

    #return result


def get_deposit_density_by_name(name):
    session = deposits_orm.get_db_session()
    statement = sa.select(deposits_orm.Density).where(deposits_orm.Density.name == name)
    result = _run_query(session, statement, cache='deposit_densities', obj_name=name)

    return result


def get_deposit_import_state_by_name(name):
    session = deposits_orm.get_db_session()
    statement = sa.select(deposits_orm.ImportState).where(deposits_orm.ImportState.name == name)
    result = _run_query(session, statement, cache='deposit_import_states', obj_name=name)

    return result


import math


#def get_surface_distance(body_radius, point1, point2) -> float:
    #"""
    #points are two-element sequence (latitude, longitude)
    #"""
    #lat1 = math.radians(point1[0])
    #lon1 = math.radians(point1[1])
    #lat2 = math.radians(point2[0])
    #lon2 = math.radians(point2[1])

    #delta_lat = lat2 - lat1
    #delta_lon = lon2 - lon1

    #a = (
        #math.sin(delta_lat / 2.0) ** 2
        #+ math.cos(lat1)
        #* math.cos(lat2)
        #* math.sin(delta_lon / 2.0) ** 2
    #)

    #angular_distance = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a),)

    #distance = body_radius * angular_distance

    #return distance


#def import_deposits() -> int:
    #"""
    #Looks in the deposits DB for any RhinoSpotter bookmarks that need to be imported to the main DB as Desposits
    #"""
    ## Min distance between bookmarks to be considered the same deposit
    ##DEPOSIT_DISTANCE_THRESHOLD = 0.0075     # About 175m?
    #DEPOSIT_DISTANCE_THRESHOLD = 100.0      # 100m
    
    ## Translate some mat/comm names
    #commodity_type_names = {
        #'lowtempdiamonds':                  'lowtemperaturediamond',
        #'low temp diamonds':                'lowtemperaturediamond',
    #}
    
    #session_deposits = deposits_orm.get_db_session()
    #session_core = db_core.get_db_session()
    
    #signal_type = get_signal_type_by_name('$PlanetaryMiningLocation_Name;')

    #statement = sa.select(deposits_orm.Deposit).where(deposits_orm.Deposit.import_state_id == 1)
    ##statement = sa.select(deposits_orm.Deposit)
    #deposits = session_deposits.scalars(statement).all()

    #print(f'Found {len(deposits)} new deposits to import')
    #c = 0
    #imported_count = 0
    
    #for imp_deposit in deposits:
        #c += 1
        
        ## Get commander
        #commander = get_or_add_commander(imp_deposit.commander.name)
        
        ## Get the body
        #statement = sa.select(db_core.Body).where(db_core.Body.name == imp_deposit.body.name)
        #bodies = session_core.scalars(statement).all()
        
        #if not bodies:
            #print(f'  ERROR: Failed to find body "{imp_deposit.body.name}" by name in core DB, skipping deposit')
            #continue
        
        #body = bodies[0]
        
        #if not body.radius:
            #print(f'ERROR: Body "{body.name}" has no radius in DB, skipping deposit')
            #continue
        
        #print(f'  Importing deposit {c}/{len(deposits)} - {imp_deposit.body.name}, loc:{imp_deposit.location}, {imp_deposit.material.name}, {imp_deposit.commander.name}')
        
        ## See if this signal is already defined on this body
        #signals = [s for s in body.signals if s.number == imp_deposit.location]
        
        #if signals:
            #signal = signals[0]
        #else:
            ## Not found, so add it
            #signal = db_core.Signal(number=imp_deposit.location, body=body, signal_type=signal_type)
            #session_core.add(signal)
            
        ## See if this deposit already exists in this signal, by its coordinates
        #material_name = imp_deposit.material.name.lower()

        #if material_name in commodity_type_names:
            #material_name = commodity_type_names.get(material_name)
        #else:
            #material_name = material_name.replace('.', '').replace(' ', '').replace('-', '')
            
        #found_deposit = None
        
        #for deposit in signal.deposits:
            #if deposit.commodity.name.lower() != material_name:
                #continue
            
            #dist = get_surface_distance(body.radius * 1000, deposit.coordinates, (imp_deposit.latitude, imp_deposit.longitude))

            #if dist < DEPOSIT_DISTANCE_THRESHOLD:
                ## Found existing deposit
                #print('  Updating existing deposit')
                #found_deposit = deposit
                #break
            
        #if not found_deposit:
            ## Make a new deposit
            #found_deposit = db_core.Deposit(
                #signal=signal,
                #coordinate_x=imp_deposit.latitude, 
                #coordinate_y=imp_deposit.longitude,
            #)
            #session_core.add(found_deposit)

        #found_deposit.rigs = imp_deposit.rigs
        
        #found_deposit.commander = commander
        #found_deposit.commander_id = commander.id
        
        #commodity = get_or_add_commodity_type(material_name)
        #found_deposit.commodity = commodity
        
        #if imp_deposit.density:
            #deposit_level = get_deposit_level_by_name(imp_deposit.density.name.lower())
            #found_deposit.density = deposit_level
        
        #if imp_deposit.amount:
            #deposit_level = get_deposit_level_by_name(imp_deposit.amount.name.lower())
            #found_deposit.amount = deposit_level
        
        #found_deposit.time_uploaded = imp_deposit.uploaded_time.astimezone(datetime.timezone.utc) 
        #found_deposit.time_marked = imp_deposit.marked_time.astimezone(datetime.timezone.utc)
        
        #if imp_deposit.depleted_time:
            #found_deposit.time_depleted = imp_deposit.depleted_time.astimezone(datetime.timezone.utc) 
        
        ## Mark this deposit as imported
        #imp_deposit.import_state_id = 2
        
        #imported_count += 1

        #session_core.commit()
        #session_deposits.commit()
        
    #session_core.commit()
    #session_deposits.commit()
            
    #print(f'DONE importing {imported_count} deposits')
    
    #return imported_count
    


### MAIN ###

if __name__ == '__main__':
    session = deposits_orm.get_db_session()
