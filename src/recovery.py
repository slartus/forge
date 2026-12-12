"""Classify provider failures and parse retry hints without scheduling retries."""
import json
import re
import time
from email.utils import parsedate_to_datetime


def error_kind(reason):
    try:
        data=json.loads(reason).get('error',{}).get('data',{})
    except (ValueError, AttributeError): data={}
    code=str(data.get('statusCode',''))
    if code=='429' or quota_error(reason): return 'quota'
    if code=='404' and 'model not found' in reason.lower(): return 'model_missing'
    if 'model not found' in reason.lower(): return 'model_missing'
    if code=='401': return 'auth'
    if code=='403': return 'forbidden'
    if data.get('isRetryable') is False: return 'permanent'
    return 'transient'

def quota_error(reason):
    return bool(re.search(r"(?i)\b429\b|rate.?limit|quota.?exceeded|insufficient.quota|resource.exhausted|too many requests", reason))

def retry_after(reason):
    m = re.search(r"(?i)retry[-_ ]?after[\"\']?\s*[:=]\s*[\"\']?([^\"\'\n,}]+)", reason)
    if not m: return 0
    try: return max(0, float(m[1].strip()))
    except ValueError:
        try: return max(0, parsedate_to_datetime(m[1].strip()).timestamp()-time.time())
        except (ValueError, TypeError, OverflowError): return 0
