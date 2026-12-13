"""
Adds a new commander to the database table, generating their new access key.
"""

import deposits_orm
import deposits_util


### MAIN ###

if __name__ == '__main__':
    session = deposits_orm.get_db_session()

    commander_name = 'Jack Sparrow'
    commander = deposits_util.get_or_add_deposit_commander(commander_name)
    session.commit()
    
    print(commander)

    print('\nDONE')