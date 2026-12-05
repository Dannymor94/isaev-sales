"""Conservative Russian intent suggestions; no effects, storage or external calls."""
import re
import unicodedata

RULE_VERSION='ru-v1'
MAX_TEXT=2000
# Explicit patterns only: abstain on unsupported forms instead of guessing.
RULES=(
    ('price','question',r'\b(?:сколько\s+стоит|какая\s+стоимость|какая\s+цена|цена|стоимость|сколько\s+денег|сколько\s+нужно\s+заплатить)\b'),
    ('housing','question',r'\b(?:размещени\w*|проживани\w*|где\s+(?:будем\s+)?жить|домик\w*|номер\w*|кроват\w*)\b'),
    ('schedule','question',r'\b(?:когда\s+(?:тур|ретрит|поездка|выезд)|какие\s+даты|даты\s+тура|расписание)\b'),
    ('payment','question',r'\b(?:как\s+оплатить|предоплат\w*|рассрочк\w*|условия\s+оплаты)\b'),
    ('program','program_requested',r'\b(?:пришлите|отправьте|покажите|можно\s+посмотреть|хочу\s+посмотреть)\s+(?:мне\s+)?программ[уы]\b'),
    ('invite','invite_requested',r'\b(?:пришлите|отправьте|дайте)\s+(?:мне\s+)?ссылку\s+на\s+бота\b'),
    ('later','later',r'\b(?:мне\s+надо\s+подумать|мне\s+нужно\s+подумать|я\s+подумаю|давайте\s+позже|пока\s+не\s+готов[аы]?|решу\s+позже)\b'),
    ('ready','ready',r'\b(?:хочу\s+поехать|хочу\s+участвовать|готов[аы]?\s+(?:поехать|участвовать)|запишите\s+меня|хочу\s+забронировать)\b'),
    ('interest','interested',r'\b(?:мне\s+интересно|интересует\s+ретрит|интересует\s+поездка|да,\s*интересно|интересно)\b'),
)
RULES=tuple((topic,event,re.compile(pattern)) for topic,event,pattern in RULES)
REFUSAL=re.compile(r'\b(?:больше\s+не\s+пишите|не\s+пишите\s+мне|не\s+связывайтесь\s+со\s+мной|прекратите\s+(?:мне\s+писать|рассылку)|не\s+присылайте\s+мне\s+сообщения|отпишите\s+меня|удалите\s+меня\s+из\s+рассылки)\b')
NEGATION=re.compile(r'\b(?:не|нет|ни|никогда|неужели|разве)\b')
UNCERTAIN=re.compile(r'\b(?:может\s+быть|возможно|не\s+знаю|если|вряд\s+ли|пожалуй|не\s+уверен[аы]?)\b')
QUOTED=re.compile(r'["«»“”„]|https?://|@\w|^\s*>',re.M)
# "Not ready yet" is delay, not permission to send; recognize only this narrow idiom.
DELAY_NEGATION=re.compile(r'\bпока\s+не\s+готов[аы]?\b')

def classify(text):
    if not isinstance(text,str) or not text.strip() or len(text)>MAX_TEXT:
        raise ValueError('Invalid intent text')
    normalized=unicodedata.normalize('NFKC',text).casefold().replace('ё','е')
    normalized=' '.join(normalized.split())
    matches=[(topic,event) for topic,event,pattern in RULES if pattern.search(normalized)]
    refusal=bool(REFUSAL.search(normalized))
    topics=list(dict.fromkeys([topic for topic,_ in matches]+(['refusal'] if refusal else [])))
    events=sorted({event for _,event in matches})
    def result(event,reason):
        return dict(rule_version=RULE_VERSION,event=event,topics=topics,reason=reason,requires_confirmation=True)
    # Quoted/reported speech, conditionals and uncertainty make even apparent refusal ambiguous.
    if QUOTED.search(text) or QUOTED.search(normalized) or UNCERTAIN.search(normalized):
        return result('unclear','ambiguous_context')
    if refusal:
        # Only direct standalone opt-outs (with polite fillers) are labelled declined.
        rest=REFUSAL.sub(' ',normalized)
        rest=re.sub(r'\b(?:пожалуйста|спасибо|прошу|добрый\s+день|здравствуйте)\b',' ',rest)
        rest=re.sub(r'[\s.,!?;:—–-]+','',rest)
        if not rest:return result('declined','explicit_optout')
        return result('unclear','possible_optout')
    if NEGATION.search(DELAY_NEGATION.sub(' ',normalized)):
        return result('unclear','negation')
    if len(events)>1:return result('unclear','multiple_events')
    if not events:return result('unclear','no_rule')
    return result(events[0],'single_event')
