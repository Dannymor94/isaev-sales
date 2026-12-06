"""Authenticated offline integration adapter; intentionally no environment flag or startup migration."""
import audience
import audience_onboarding
import audience_evidence as evidence
from audience_catalog import catalog
from audience_lifecycle import inventory

def dispatch_audience(bot,actor,op,data):
    audience.guard(bot,actor)
    if op=='audience_catalog':
        return catalog(bot,actor,data.get('search',''),data.get('source'),data.get('tour'),
                       data.get('consent'),data.get('offset',0))
    if op=='audience_lifecycle_inventory':
        return inventory(bot,actor,data.get('target_id'))
    if op=='audience_tour_register':
        return evidence.register_tour(bot,actor,data.get('tour_id'),data.get('label'))
    if op=='audience_participation_retract':
        return evidence.retract_participation(bot,actor,data.get('target_id'),data.get('tour_id'),data.get('evidence_ref'),data.get('verified'))
    if op=='audience_participation_confirm':
        return evidence.confirm_participation(bot,actor,data.get('target_id'),data.get('tour_id'),
                                              data.get('evidence_ref'),data.get('verified'))
    if op=='audience_consent_record':
        return evidence.record_consent(bot,actor,data.get('target_id'),data.get('purpose'),
                                       data.get('decision'),data.get('version'),data.get('evidence_ref'),data.get('verified'))
    if op=='audience_source_register':
        return audience.register_source(bot,actor,data.get('source_id'),data.get('label'))
    if op in ('audience_preview','audience_apply'):
        mode=data.get('mode')
        if mode not in ('existing','new'):raise ValueError('Invalid import mode')
        module=audience if mode=='existing' else audience_onboarding
        if op=='audience_preview':
            return module.preview(bot,actor,data.get('csv'))
        return module.apply(bot,actor,data.get('csv'),data.get('batch_id'),data.get('fingerprint'))
    raise ValueError('Unknown audience operation')
