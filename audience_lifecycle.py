"""Synthetic lifecycle review: known relational footprint only, never deletes data.

Not a complete subject-access report or erasure authorization. External copies,
free text, shared batch digests and historical backups require separate review.
"""
from audience import guard,transaction
from audience_evidence import prospect

# Static identifiers only. No user-controlled SQL identifiers or raw text returned.
DIRECT={
    'prospects':'target_id','prospect_events':'target_id','audience_attribution':'target_id',
    'audience_onboarding_evidence':'target_id','audience_participation':'target_id',
    'audience_participation_retractions':'target_id','audience_consent_events':'target_id','invitations':'target_id',
    'clients':'id','profiles':'client_id','client_topics':'client_id',
    'topic_cards':'client_id','topic_card_pins':'client_id','ownership_events':'client_id',
    'client_notes':'client_id','scoped_routes':'client_id','deals':'client_id',
    'contact_restrictions':'client_id','contact_restriction_events':'client_id',
    'card_recovery_events':'client_id','topic_recovery_events':'client_id',
    'reply_queue':'client_id','reply_reviews':'client_id','update_context':'client_id',
    'scenario_instances':'client_id',
}
DEAL=('deal_events','deal_next_actions','next_action_events','deal_classification_events',
      'deal_terms','deal_term_events','payment_entries','followup_drafts','followup_events',
      'deal_corrections','scenario_transitions')
UPDATE=('inbox','outbox','incident_reviews')

def inventory(bot,actor,target):
    guard(bot,actor)
    with transaction(bot.db):
        prospect(bot,target)
        db=bot.db
        counts={t:db.execute(f'SELECT count(*) FROM {t} WHERE {c}=?',(target,)).fetchone()[0]
                for t,c in DIRECT.items()}
        for t in DEAL:
            counts[t]=db.execute(f'SELECT count(*) FROM {t} WHERE deal_id IN (SELECT id FROM deals WHERE client_id=?)',(target,)).fetchone()[0]
        for t in UPDATE:
            counts[t]=db.execute(f'SELECT count(*) FROM {t} WHERE update_id IN (SELECT update_id FROM update_context WHERE client_id=?)',(target,)).fetchone()[0]
        counts['invitation_events']=db.execute('SELECT count(*) FROM invitation_events WHERE invitation_id IN (SELECT id FROM invitations WHERE target_id=?)',(target,)).fetchone()[0]
        counts['shared_batches']=db.execute('SELECT count(DISTINCT batch_id) FROM audience_attribution WHERE target_id=?',(target,)).fetchone()[0]
        return {'counts':counts,'complete':False,'deletion_authorized':False,
                'external_review_required':True}
