# -*- coding: utf-8 -*-
"""바이오 탭 공통: 약 이름 정리, 시험약·대조약 가르기, 같은 약 묶기."""
import re
from collections import Counter, defaultdict

CODE = re.compile(r'^[a-z]{1,8}[- ]?\d{2,}[a-z0-9]*(?:-\d+[a-z]*)*$')
FORM = (r'tablets?|capsules?|injections?|infusions?|solutions?|suspensions?|oral|intravenous|iv|sc|subcutaneous|'
        r'intramuscular|im|intravitreal|topical|film[- ]coated|extended[- ]release|granules|powder|cream|gel|ointment|'
        r'eye drops?|ophthalmic|nasal spray|inhalation|inhaled|inhaler|monotherapy|pre-?filled (?:pen|syringe)s?|'
        r'auto-?injectors?|lyophilized|sterile|low|high|medium|mid|dose|dosage|regimen|group|arm|cohort|part|treatment|'
        r'therapy|administration|formulation|for|once|daily|higher|lower|formulations?|weekly|monthly|every|weeks?|q\d*w|qd|bid|maintenance|induction|'
        r'drug product|active|experimental|test|open[- ]label|adult|pediatric|sachets?|vials?|pens?')
FORM_TAIL = re.compile(rf'(?:[\s,;:-]+(?:{FORM}|[a-d]|[ivx]{{1,3}}|\d))+$')
FORM_HEAD = re.compile(r'^(?:oral|intravenous|subcutaneous|topical|inhaled|intravitreal|low[- ]dose|high[- ]dose|sc|iv|recombinant)\s+')
DOSE = re.compile(r'[\s,(]*\b\d[\d.,/ -]*\s*(?:mg|mcg|µg|μg|ug|ml|iu|%|g|kg|gy|mci|gbq|units?|u|nmol|vg)\b.*$')
NOT_DRUG = re.compile(
    r'placebo|sham|vehicle|standard|usual care|best supportive|^soc$|^bsc$|^control|saline|sugar pill|dummy|questionnaire|'
    r'surgery|radiotherapy|radiation|biopsy|imaging|\bmri\b|\bct\b|^pet|blood (?:draw|sample)|quality of life|laboratory|'
    r'physician|investigator|^chemotherap|chemotherapy$|background|^other |rescue|exercise|^diet|counsel|device|observation|'
    r'no (?:treatment|intervention)|follow|endocrine therapy|hormon\w+ therapy|androgen deprivation|^adt$|test$|matching|^comparator|^r-chop$|^chop$|^folfox|^folfiri|'
    r'^folfirinox|^mfolfox|^xelox|^capox|^bcg$|^insulin$|metformin background|lifestyle|vitamin|calcium|folic acid|statin therapy|^statins?$|^dmards?$|^csdmards?$|corticosteroids?$|^steroids?$|antihistamine|^water$|dextrose|^glucose$')
BACKGROUND = {w.strip() for w in '''
carboplatin, cisplatin, oxaliplatin, nedaplatin, paclitaxel, nab-paclitaxel, docetaxel, gemcitabine, pemetrexed, etoposide, capecitabine,
5-fluorouracil, 5-fu, fluorouracil, leucovorin, levoleucovorin, calcium folinate, folinic acid, irinotecan, doxorubicin, epirubicin,
cyclophosphamide, vincristine, prednisone, prednisolone, prednisone or prednisolone, methylprednisolone, dexamethasone, methotrexate,
cytarabine, daunorubicin, fludarabine, bendamustine, melphalan, ifosfamide, mesna, s-1, tegafur, temozolomide, letrozole, anastrozole,
exemestane, tamoxifen, goserelin, leuprolide, leuprorelin, fulvestrant, metformin, filgrastim, pegfilgrastim, acetaminophen, paracetamol,
diphenhydramine, ibuprofen, aspirin, hydroxyurea, azacitidine, busulfan, topotecan, eribulin, vinorelbine, mitomycin, granisetron,
ondansetron, omeprazole, hydrocortisone, mycophenolate mofetil, mycophenolate, tacrolimus, cyclosporine, levothyroxine, loperamide,
atorvastatin, rosuvastatin, rituximab, trastuzumab, bevacizumab, bortezomib'''.split(',')}
INN = re.compile(r'(?:mab|nib|tide|cept|gene|leucel|siran|rsen|vir|glipron|ciclib|parib|stat|vedotin|deruxtecan|tecan|floxacin|sartan|prazole|statin|gliptin|gliflozin|oxetine|azole|azine|ide|one|ol|ine|ate|im|an|il|en|on|in|ib|ast|ant|ax|or)$')
GENERIC_ALIAS = re.compile(r'therap|treat|vaccine$|antibod|inhibitor|insulin$|^drug|control|study|blind|arm|dose|inject|biosimilar|reference|agonist|cells?$|protein|factor|soluble|comparator')


def clean(name):
    """약 이름을 비교용 소문자 이름으로. 용량·제형·상표 기호를 뗀다."""
    s = name.lower().replace('®', '').replace('™', '').replace('©', '').replace('–', '-').replace('‐', '-').replace('‑', '-')
    s = re.sub(r'^(?:drug|biological|genetic|combination product|other)\s*:\s*', '', s)
    s = re.sub(r'\([^)]*\)|\[[^\]]*\]', ' ', s)
    s = DOSE.sub('', s)
    s = re.sub(r'\s+', ' ', s).strip(' ,.;:-/+')
    for _ in range(3):
        t = FORM_HEAD.sub('', FORM_TAIL.sub('', s)).strip(' ,.;:-/+')
        if t == s or not t:
            break
        s = t
    s = re.sub(r'-[a-z]{4}$', '', s) if re.search(r'(?:mab|cept|ase|tide|tin|tecan|kin|stim|alfa|leucel|vec|feron)-[a-z]{4}$', s) else s
    s = re.sub(r'\s+(?:calcium|potassium|disodium|magnesium|decanoate|monohydrate|dihydrate|bromide|chloride|hydrochloride|hcl|sodium|sulfate|mesylate|maleate|tosylate|citrate|acetate|succinate|besylate|fumarate|phosphate|tartrate|hydrobromide)$', '', s)
    if CODE.match(s):
        s = re.sub(r'^([a-z]+)[- ]?(\d)', r'\1-\2', s)
        s = re.sub(r'^(ly|pf|azd|abbv|bms|gsk|ro|rg|sar|bay|bi|mk|jnj|tak|amg|regn|vx|ds|gs|nnc|ucb|hrs|shr|sym|ak|ibi)-', r'\1-', s)
    return s


def parts(name):
    """복합제 표기를 성분별로 나눈다. 백신·항원 이름은 그대로 둔다."""
    base = clean(name)
    if 'vaccine' in base or 'and' not in base and '+' not in base and '/' not in base and ' plus ' not in base and ' combined with ' not in base and ' in combination with ' not in base:
        return [base] if base else []
    out = [clean(p) for p in re.split(r'\s+and\s+|\s*\+\s*|\s+plus\s+|\s+(?:in combination|combined) with\s+|(?<=[a-z]{4})/(?=[a-z]{4})', base)]
    return [p for p in out if len(p) > 1]


STOP = set('''formulation formulations single double coated reformulated immunotherapy therapeutic product products sequence period stage phase option strategy treatment active part regimen subcutaneous subcutaneously intramuscular intranasal inhalation capsule capsules tablet tablets cohort group arm
administered drug product intravenous injection vaccine biosimilar reference originator endocrine steroid antibiotic antibiotics opioid insulin intervention study medication'''.replace('\n', ' ').split(' ')) | {
    'precision delivery mechanism', 'h1 receptor antagonist', 'h2 receptor antagonist', 'steroid mouthwash', 'granulocyte colony-stimulating factor',
    'study drug', 'investigational product', 'investigational drug', 'test product', 'reference product', 'drug product', 'gene therapy', 'proton pump inhibitor', 'topical anesthetic', 'local anesthetic', 'active drug', 'active treatment'}


def is_drug(name):
    return name not in STOP and len(name) > 2 and len(name) < 90 and not NOT_DRUG.search(name) and re.search(r'[a-z]', name) is not None


class Aliases:
    """개발 코드·괄호 속 이름·다른 이름으로 같은 약을 묶는다."""

    def __init__(self, manual=None):
        self.count = Counter()
        self.edges = Counter()
        self.manual = manual or {}

    def add(self, intervention):
        raw, others = intervention.get('name', ''), intervention.get('otherNames', []) or []
        names = [p for p in parts(raw) if is_drug(p)]
        for n in names:
            self.count[n] += 1
        if len(names) != 1 or len(parts(raw)) != 1:
            return
        found = set()
        for text in re.findall(r'\(([^)]*)\)', raw) + list(others):
            if re.search(r'\band\b|\+| plus |placebo', text.lower()):
                continue
            for piece in re.split(r'[,;/]', text):
                alias = clean(piece)
                if alias == names[0] or not is_drug(alias) or alias in BACKGROUND:
                    continue
                if CODE.match(alias) or (re.fullmatch(r'[a-z]{6,}(?: [a-z]{5,})?', alias) and not GENERIC_ALIAS.search(alias)):
                    found.add(alias)
        if names[0] in BACKGROUND:
            return
        # 한 항목에 같은 회사 코드가 셋 이상이면 여러 약을 한 줄에 적은 것이라 잇지 않는다.
        if len([a for a in found if CODE.match(a)]) > 4:
            return
        for alias in found:
            self.edges[tuple(sorted((names[0], alias)))] += 1

    def build(self):
        """이름마다 가장 많이 같이 적힌 짝 하나에만 붙인다. 연쇄로 묶으면 다른 약끼리 이어진다."""
        never = {tuple(sorted(p)) for p in self.manual.get('never_merge', [])}
        partners = defaultdict(Counter)
        for (a, b), votes in self.edges.items():
            if (a, b) not in never:
                partners[a][b] += votes
                partners[b][a] += votes
        target = {}
        for name, near in partners.items():
            words = Counter({k: v for k, v in near.items() if not CODE.match(k) and k not in BACKGROUND and len(k.split()) <= 4})
            if CODE.match(name):
                pool = words or near
                total = sum(pool.values())
                best = max(pool, key=lambda k: (pool[k], self.count[k], k))
                if pool[best] / total >= 0.5 and (words or self.count[best] > self.count[name]):
                    target[name] = best
            elif words:
                # 상표·이명 → 성분명. 둘 다 성분명 꼴이면 서로 다른 약으로 본다.
                best = max(words, key=lambda k: (words[k], self.count[k], k))
                if (words[best] >= 2 and words[best] / sum(words.values()) >= 0.6 and self.count[best] > 2 * self.count[name]
                        and not (INN.search(name) and INN.search(best))):
                    target[name] = best
        forced = {n: g[0] for g in self.manual.get('same', []) for n in g}
        self.label, self.members = {}, defaultdict(set)
        for name in set(self.count) | set(partners) | set(forced):
            here, seen = name, set()
            while here not in forced and here in target and here not in seen:
                seen.add(here)
                here = target[here]
            here = forced.get(here, here)
            self.label[name] = here
            self.members[here].add(name)

    def canon(self, name):
        return self.label.get(name, name)


def drugs_of(arms_module, aliases):
    """(시험약, 대조약, 추가 여부). 시험군에만 있는 약이 시험약, 활성 대조군에만 있는 약이 대조약."""
    kinds = {}
    for i in arms_module.get('interventions', []):
        ok = i.get('type') in ('DRUG', 'BIOLOGICAL', 'GENETIC', 'COMBINATION_PRODUCT')
        kinds[i.get('name', '')] = [aliases.canon(p) for p in parts(i.get('name', '')) if is_drug(p)] if ok else []
    exp, act, other = [], [], []
    has_exp = has_control = False
    for g in arms_module.get('armGroups', []):
        names = [d for raw in g.get('interventionNames', []) for d in kinds.get(raw.split(': ', 1)[-1], [])]
        kind = g.get('type')
        if kind == 'EXPERIMENTAL':
            has_exp = True
            exp += names
        else:
            has_control = has_control or kind in ('ACTIVE_COMPARATOR', 'PLACEBO_COMPARATOR', 'NO_INTERVENTION', 'SHAM_COMPARATOR')
            (act if kind == 'ACTIVE_COMPARATOR' else other).extend(names)
    uniq = lambda xs: list(dict.fromkeys(xs))
    everything = uniq([d for v in kinds.values() for d in v])
    core = lambda xs: [d for d in xs if d not in BACKGROUND]
    if has_exp:
        test = [d for d in uniq(exp) if d not in act and d not in other]
        test = core(test) or test or core(uniq(exp)) or uniq(exp)
    else:
        test = core(everything) or everything
    test = test[:4]
    versus = [d for d in uniq(act) if d not in exp and d not in test][:6] if has_exp else []
    backbone = [d for d in uniq(exp) if d not in test][:6] if has_exp and has_control else []
    return test, versus, backbone
