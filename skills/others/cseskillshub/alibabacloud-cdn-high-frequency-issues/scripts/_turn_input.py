"""Keep evidence presence independent of lexical features used to choose a procedure."""
import re
import unicodedata

_URL = re.compile(r'(?:https?|wss?)://[^\s\u3000-\u303f\u4e00-\u9fff，。；！？、<>)）]+', re.I)
_HOST = re.compile(r'(?<![a-z0-9_-])(?:[a-z0-9_-]+\.)+[a-z]{2,}(?![a-z0-9_-])', re.I | re.ASCII)
_SLOT = {'U': r'\[(?:链接|URL)\]|⟦U⟧', 'H':r'\[(?:域名|DOMAIN)\]|⟦H⟧', 'I':r'\[(?:地址|IP)\]|⟦I⟧', 'A':r'\[(?:图片|附件)\]|⟦A⟧'}
_EVENT = re.compile(r'(?:来电咨询\s*(?:\[新\])?|通话结束(?:[,，;；。\s]*(?:(?:来电|通话|呼入|接通)时间[:：\s]*)?\d{4}[-/.年]\d{1,2}[-/.月]\d{1,2}日?(?:\s+\d{1,2}:\d{2}(?::\d{2})?)?)?)[.!。！\s]*', re.I)

def interpret(text):
    s=unicodedata.normalize('NFKC',text or '').strip()
    if _EVENT.fullmatch(s):return '',frozenset(),'event'
    s=_URL.sub('⟦U⟧',s);s=_HOST.sub('⟦H⟧',s);found=set()
    for name,pattern in _SLOT.items():
        if re.search(pattern,s,re.I):
            found.add(name);s=re.sub(pattern,'⟦'+name+'⟧',s,flags=re.I)
    rest=re.sub(r'⟦[UHIA]⟧|[\s,，。;；:：?？!！、（）()]','',s)
    return s,frozenset(found),'evidence_only' if found and not rest else 'question'
