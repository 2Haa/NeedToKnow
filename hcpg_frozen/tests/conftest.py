from pathlib import Path
import pytest
from hcpg import *

ROOT=Path(__file__).resolve().parents[1]

@pytest.fixture
def data(): return TrustedData(ROOT/'fixtures')

@pytest.fixture
def auth(): return AuthContext(tenant_id='test',principal_id='analyst')

@pytest.fixture
def guard(data,tmp_path): return HCPG(data,DisclosureLedger(tmp_path/'ledger.sqlite3'))
