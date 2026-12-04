"""Pure normalization and analytical rules, independent of Neo4j."""
import hashlib
import json
import math
from collections import deque
from datetime import timedelta

import pandas as pd

HOUR = timedelta(hours=1)
# Data sources a Sensor id can come from. The source is part of every id, so the
# default 'EEA' keeps all existing EEA sensor and observation ids unchanged.
SOURCES = ('EEA', 'SENSOR_COMMUNITY')


def digest(parts):
    return hashlib.sha256(json.dumps(parts, sort_keys=True, default=str,
                                     separators=(',', ':')).encode()).hexdigest()


def timestamp(value, timezone=None):
    t = pd.Timestamp(value)
    if pd.isna(t):
        raise ValueError('missing timestamp')
    if t.tzinfo is None:
        if not timezone:
            raise ValueError('naive timestamp requires --source-timezone')
        t = t.tz_localize(timezone, ambiguous='raise', nonexistent='raise')
    return t.tz_convert('UTC').to_pydatetime()


def normalize(row, revision, timezone=None, filename='', metadata=None, source='EEA'):
    if revision < 0:
        raise ValueError('revision must be nonnegative')
    if source not in SOURCES:
        raise ValueError('unknown source: ' + str(source))
    point = str(row.get('Samplingpoint', '')).strip()
    if not point or point in ('None', 'nan'):
        raise ValueError('missing Samplingpoint')
    if float(row['Pollutant']) != 6001:
        raise ValueError('only PM2.5 pollutant 6001 supported')
    agg = row['AggType']
    if agg not in ('hour', 'day'):
        raise ValueError('unsupported AggType')
    if row['Unit'] not in ('ug.m-3', 'µg/m³', 'ug/m3'):
        raise ValueError('unsupported Unit')
    start, end = timestamp(row['Start'], timezone), timestamp(row['End'], timezone)
    if end - start != (HOUR if agg == 'hour' else 24 * HOUR):
        raise ValueError('aggregation duration mismatch')
    if start.minute or start.second or start.microsecond:
        raise ValueError('interval must start on an hour boundary in UTC')
    validity = int(row['Validity'])
    if float(row['Validity']) != validity:
        raise ValueError('Validity must be an integer')
    try:
        value = float(row['Value'])
    except (ValueError, TypeError):
        value = None
    reason = ''
    if validity != 1:
        reason = 'source_invalid'
    elif value is None or not math.isfinite(value):
        reason = 'missing_or_nonfinite'
    elif value in (-999, 999):
        reason = 'placeholder'
    elif value < 0:
        reason = 'negative'
    if value is not None and not math.isfinite(value):
        value = None
    sensor_id = source + ':' + point
    identity = digest([source, point, '6001', agg, start.isoformat()])
    payload = dict(sensor_id=sensor_id, sampling_point=point, source=source,
                   pollutant=6001, agg=agg, start=start.isoformat(), end=end.isoformat(),
                   value=value, raw_value=str(row['Value']), validity=validity,
                   valid=not reason, invalid_reason=reason, unit='ug/m3',
                   result_time=str(row.get('ResultTime', '')),
                   observation_log=str(row.get('FkObservationLog', '')),
                   verification=str(row.get('Verification', '')),
                   data_capture=str(row.get('DataCapture', '')))
    # Numeric formatting must not create a false correction (20 vs Decimal('20.0')).
    hashed = {k: v for k, v in payload.items() if k != 'raw_value'}
    return dict(payload, id=identity, revision=revision, fingerprint=digest(hashed),
                revision_id=digest([identity, revision]), filename=filename,
                station_id=(metadata or {}).get(point, ''),
                source_start=str(row['Start']), source_end=str(row['End']),
                normalization_timezone=timezone or 'aware timestamp')


def revision_status(current, incoming, historical=None):
    if historical is not None and historical != incoming['fingerprint']:
        return 'conflicting'
    if current is None:
        return 'imported'
    if incoming['revision'] < current['revision']:
        return 'stale'
    if incoming['revision'] == current['revision']:
        return 'unchanged' if incoming['fingerprint'] == current['fingerprint'] else 'conflicting'
    return 'updated'


def episodes(rows):
    """One sensor, sorted UTC rows. Rolling at t represents [t,t+1h), using t-23h..t."""
    window, result = deque(maxlen=24), []
    previous = None
    for row in sorted((r for r in rows if r['agg'] == 'hour'), key=lambda r: r['start']):
        t = timestamp(row['start'])
        if previous is not None and t != previous + HOUR:
            window.clear()
        previous = t
        if not row['valid']:
            window.clear()
            continue
        window.append(row['value'])
        if len(window) != 24 or sum(window) / 24 <= 15:
            continue
        end = t + HOUR
        if result and result[-1]['end'] == t:
            result[-1]['end'] = end
        else:
            result.append(dict(start=t, end=end))
    return result


def overlap(a, b):
    start, end = max(a['start'], b['start']), min(a['end'], b['end'])
    return (start, end, (end-start).total_seconds()) if start < end else None


def neighbour_pairs(rows):
    seen, result = set(), []
    for row in rows:
        a, b = sorted((row['district_a'], row['district_b']))
        if not a or not b or a == b:
            raise ValueError('empty or self neighbour')
        if (a, b) in seen:
            raise ValueError('duplicate/reversed neighbour: ' + a + ',' + b)
        seen.add((a, b))
        length = row.get('shared_border_m', '')
        length = float(length) if length else None
        if length is not None and (not math.isfinite(length) or length <= 0):
            raise ValueError('shared border must be positive metres')
        result.append(dict(a=a, b=b, shared_border_m=length))
    return result


CANDIDATE_FIELDS = (
    'sensor_id', 'station_id', 'district_id', 'longitude', 'latitude',
    'evidence_year', 'boundary_distance_m', 'evidence_source', 'limitations',
)


def normalize_candidate_mapping(row):
    """Review-only evidence: never equivalent to a verified LOCATED_IN mapping."""
    result = {}
    for field in CANDIDATE_FIELDS:
        value = row.get(field)
        if value is None or not str(value).strip():
            raise ValueError('missing candidate field: ' + field)
        result[field] = str(value).strip()
    for field in ('longitude', 'latitude', 'boundary_distance_m'):
        result[field] = float(result[field])
        if not math.isfinite(result[field]):
            raise ValueError('candidate coordinate/distance must be finite')
    if not (-180 <= result['longitude'] <= 180 and -90 <= result['latitude'] <= 90):
        raise ValueError('candidate coordinate out of range')
    if result['boundary_distance_m'] < 0:
        raise ValueError('negative boundary distance')
    result['evidence_year'] = int(result['evidence_year'])
    if not 1900 <= result['evidence_year'] <= 9999:
        raise ValueError('invalid evidence year')
    result['id'] = digest(['candidate-location-v1', result])
    result['status'] = 'provisional'
    result['eligible_for_analysis'] = False
    result['coordinate_interpretation'] = 'WGS84 assumed for historical DMS; not confirmed'
    return result
