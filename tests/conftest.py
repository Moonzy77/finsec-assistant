import csv,io
from datetime import datetime,timedelta,timezone
import pytest
from finsec.ingestion.csv_reader import parse_csv
HEADER=['transaction_id','timestamp','sender_id','receiver_id','amount','currency','description']
EPOCH=datetime(2026,1,1,tzinfo=timezone.utc)

def make_csv(rows):
    out=io.StringIO(newline='');w=csv.writer(out,lineterminator='\n');w.writerow(HEADER)
    for i,(t,a,b,m,*rest) in enumerate(rows):
        stamp=(EPOCH+timedelta(seconds=t)).isoformat(timespec='seconds').replace('+00:00','Z') if isinstance(t,int) else t
        w.writerow([f'T{i:04}',stamp,a,b,f'{m//100}.{m%100:02d}' if isinstance(m,int) else m,'RUB',rest[0] if rest else ''])
    return out.getvalue().encode()
@pytest.fixture
def dataset():return lambda rows:parse_csv(make_csv(rows))
