"""Explicit, runtime-verified opt-in IES beam. No RAW response remapping."""
import hashlib
import math
from pathlib import Path

ASSET='/Game/SpearCalibration/BeaconMatchedCandidate_v2.BeaconMatchedCandidate_v2'
SUPPORTED_ASSETS={f'/Game/SpearCalibration/BeaconMatchedCandidate_v{v}.BeaconMatchedCandidate_v{v}' for v in (1,2)}
ASSET_FILE=Path(__file__).resolve().parents[2]/'cpp/unreal_projects/SpearSim/Content/SpearCalibration/BeaconMatchedCandidate_v2.uasset'
CONTRACT='spear.matched_beacon.radial_ies.v1'
INNER,OUTER=88.,89.


def asset_file(asset):
    if asset not in SUPPORTED_ASSETS:raise ValueError('Unsupported explicit beacon asset')
    return ASSET_FILE.parent/(asset.rsplit('.',1)[-1]+'.uasset')


def verify_recorded_asset(record):
    validate(record)
    if hashlib.sha256(asset_file(record['asset']).read_bytes()).hexdigest()!=record['asset_sha256']:
        raise ValueError('Recorded IES asset hash mismatch')


def apply(game,spot,asset=ASSET):
    path=asset_file(asset)
    profile=game.unreal_service.load_object(uclass='UTextureLightProfile',name=asset)
    spot.SetIESTexture(NewValue=profile)
    spot.SetUseIESBrightness(bNewValue=False)
    # The IES owns beam shaping; the old 30-degree cone must not clip its tail.
    spot.SetOuterConeAngle(NewOuterConeAngle=OUTER)
    spot.SetInnerConeAngle(NewInnerConeAngle=INNER)
    return profile,hashlib.sha256(path.read_bytes()).hexdigest(),asset


def readback(spot,profile,asset_hash,asset=ASSET):
    actual=spot.get_property_value('IESTexture',as_handle=True)
    if actual!=profile.uobject:
        raise ValueError('Matched beacon IES identity readback mismatch')
    use_brightness=spot.get_property_value('bUseIESBrightness',as_value=True)
    multiplier=profile.get_property_value('TextureMultiplier',as_value=True)
    brightness=profile.get_property_value('Brightness',as_value=True)
    record=dict(contract=CONTRACT,asset=asset,asset_sha256=asset_hash,
        ies_identity_verified=True,use_ies_brightness=use_brightness,
        texture_multiplier=multiplier,imported_brightness=brightness,
        center_candela_per_percent=34.,radial_symmetry_assumed=True,
        sensor_response_applied=False,hardware_radiometrically_certified=False)
    validate(record)
    return record


def validate(record):
    if (record.get('contract')!=CONTRACT or record.get('asset') not in SUPPORTED_ASSETS
            or record.get('ies_identity_verified') is not True
            or record.get('use_ies_brightness') is not False
            or record.get('sensor_response_applied') is not False
            or not math.isclose(float(record.get('texture_multiplier',0)),1.,abs_tol=1.e-6)
            or not math.isclose(float(record.get('imported_brightness',0)),3400.,abs_tol=.01)):
        raise ValueError('Matched beacon photometry/identity evidence invalid')
    digest=record.get('asset_sha256','')
    if len(digest)!=64 or any(c not in '0123456789abcdef' for c in digest):
        raise ValueError('Matched beacon asset hash invalid')


def require_cones(record):
    matched=record.get('matched_beacon')
    if matched is not None:
        validate(matched)
    inner,outer=(INNER,OUTER) if matched is not None else (26.,30.)
    if (not math.isclose(float(record['actual_inner_half_angle_degrees']),inner,abs_tol=1.e-6)
            or not math.isclose(float(record['actual_outer_half_angle_degrees']),outer,abs_tol=1.e-6)):
        raise ValueError('Runtime beam cone does not match declared profile')
