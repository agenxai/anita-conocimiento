"""Bounded deterministic fidelity checks; not a semantic grounding guarantee."""
import re
import unicodedata

FREQUENCIES = {
    'daily': r'\b(?:(?:al|por|cada)\s+d[ií]a|diari[oa]s?|diariamente)\b',
    'weekly': r'\b(?:(?:por|cada)\s+semana|semanal(?:es|mente)?)\b',
    'monthly': r'\b(?:(?:por|cada)\s+mes|mensual(?:es|mente)?)\b',
}
CONDITION_START = r'^(?:ajustar\b|si\b|en\s+calor\b)'
QUANTITY = r'\d[^.!?]{0,35}\b(?:g|kg|mg|ml|gramos?|kilogramos?|mililitros?|raciones?)\b'

def normalized(text):
    return ' '.join(''.join(c for c in unicodedata.normalize('NFD', text.casefold()) if unicodedata.category(c) != 'Mn').split())

def preserve_fidelity(answer, question, history, cited_units):
    """Remove unsupported frequency only; append exact explicit quantity caveats.

    Age/range mentions never establish frequency support. Only cited technical
    units are eligible; no retrieved-but-uncited text can authorize a statement.
    """
    warnings=[]
    support=' '.join([question]+[turn.content for turn in history if turn.role=='user']+[u['title']+' '+u['text'] for u in cited_units])
    for family, pattern in FREQUENCIES.items():
        if re.search(pattern,answer,re.IGNORECASE) and not re.search(pattern,support,re.IGNORECASE):
            answer=re.sub(pattern,'',answer,flags=re.IGNORECASE)
            warnings.append('fidelity_removed_unsupported_frequency:'+family)
    answer=re.sub(r'[ \t]+',' ',answer)
    answer=re.sub(r' +([,.;:!?])',r'\1',answer).strip()
    if re.search(QUANTITY,answer,re.IGNORECASE):
        for unit in cited_units:
            for sentence in re.split(r'(?<=[.!?])\s+',unit['text'].strip()):
                if re.match(CONDITION_START,sentence,re.IGNORECASE) and normalized(sentence).rstrip('.!?') not in normalized(answer):
                    answer=answer.rstrip()+(' ' if answer.endswith(('.', '!', '?')) else '. ')+sentence
                    warnings.append('fidelity_preserved_source_condition')
    return answer,list(dict.fromkeys(warnings))
