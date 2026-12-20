import tempfile,os
from streamlit.testing.v1 import AppTest
with tempfile.TemporaryDirectory() as td:
 os.environ.update(SS_FILE=td+'/temp.db',MANAGER_PASSWORD='fixture')
 a=AppTest.from_file('app.py',default_timeout=20).run()
 def btn(t):
  x=next(x for x in a.button if x.label==t)
  assert not x.disabled,t
  x.click().run()
  assert not a.exception,a.exception
  print(t)
 a.text_input[0].set_value('fixture');btn('Open workspace')
 btn('Start practice')
 for n in ['Inventory','Orders','Suppliers','Approvals','Disruptions','Audit log','System checks','Run checks','Overview','Report disruption','Extract details']:btn(n)
 assert a.number_input[0].value==7
 a.checkbox[0].check();a.run()
 for n in ['Confirm and analyse','Approve purchase request','Reopen for editing • void approval','Approve purchase request','Simulate handoff','Exit practice']:btn(n)
 import sqlite3
 assert sqlite3.connect(td+'/temp.db').execute('select count(*) from ss_cases').fetchone()[0]==4
