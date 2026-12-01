# -*- coding: utf-8 -*-
"""Verify the database. CI runs this on every pull request.

    python3 tools/verifier.py [database-dir]

It refuses what a machine can refuse, so that a reviewer only spends attention
on what needs judgement: is this source serious, is this figure plausible for
this device. A rule a human has to remember is a rule that stops being applied
around the thirtieth contribution.
"""
import json, os, re, sys

# --fix REWRITES THE COUNTERS INSTEAD OF REPORTING THEM. Added 2026-11-27 after
# adding six records took longer to recount than to read: every new device moved
# eight figures in four files (README, SCHEMA, CONSUMING, fields.json), each one
# reported by this guard with the right value beside it, and each one then typed
# in by hand. A figure the machine already knows should not be retyped by a
# person - that is where the next wrong figure comes from. So `--fix` writes the
# value the guard computed, in place, and says what it changed. CI never passes
# --fix: there the guard stays a guard, and a stale figure still fails the build.
# Only COUNTS are rewritten. A spelled-out number is still refused, and every
# other rule still fails, because those need a human to decide.
FIX = "--fix" in sys.argv[1:]
_ARGS = [a for a in sys.argv[1:] if a != "--fix"]
DB = _ARGS[0] if _ARGS else os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "database")
errors, warnings, fixed = [], [], []
IDENTITY_KEYS = {"id", "kind", "brand", "model", "aliases", "usb", "superseded_by"}
ALIAS_RELATIONS = {"spelling", "edition", "neighbour"}
KINDS = {"dac", "network_player"}

# A SYMBOLIC LINK IN THE TREE IS A FILE SOMEWHERE ELSE, READ AS IF IT WERE HERE.
# Measured 2026-12-01: none of the three tools looked. `os.walk` does not
# DESCEND into a linked directory, which is why this never showed up as a loop
# or a duplicate - it just lists it, and then `open()` follows the link like any
# other path. So the tree looked clean while the content came from outside it.
#
# WHAT THAT COSTS, concretely, on a public registry that takes contributions
# from strangers: a proposal adds `database/devices/x/y/identity.json` as a link
# to a credentials JSON on the maintainer's machine. The file parses - it is
# valid JSON - the verifier accepts it, and `build.py` copies its content into
# `dist/`, which is committed and published. Nothing in the review shows it:
# the diff holds a one-line link, and the secret only appears on the machine
# that runs the build. The person who leaks the file is the one checking it.
#
# THE RULE IS THE SIMPLE ONE, not a containment test: NO LINK AT ALL under the
# data tree. A link pointing inside the tree is no safer to allow - it makes one
# record answer to two paths, so a reviewer who fixes one copy has not fixed the
# other - and the database has never needed one. The second pass stays as a
# belt: a path that resolves outside the tree it was found in is refused even if
# no component of it is a link (a bind mount, a junction).
#
# ANCHORED ON `DB`, NOT ON THE REPOSITORY: `tools/mutants.py` runs this verifier
# against a throwaway copy in /tmp, so the repository root is the wrong fence.
# What must hold is that the data tree reads only itself.
_db_real = os.path.realpath(DB)
for _root, _dirs, _files in os.walk(DB):
    for _name in sorted(_dirs) + sorted(_files):
        _p = os.path.join(_root, _name)
        _rel = os.path.relpath(_p, DB)
        if os.path.islink(_p):
            errors.append("%s: symbolic link. The tree must hold its own files: "
                          "a link is read as if it were here, so it can carry a "
                          "file from outside into the published artefact" % _rel)
        elif not (os.path.realpath(_p) + os.sep).startswith(_db_real + os.sep):
            errors.append("%s: resolves outside the database tree (%s). Refused "
                          "for the same reason as a link" % (_rel, os.path.realpath(_p)))

# A QUOTE FIELD IS NOT A BLOCK OF SOMEONE ELSE'S TEXT. It is a curator's account
# of a page, with fragments of the maker's own words set inside guillemets, and
# ONLY THOSE FRAGMENTS ARE SOMEONE ELSE'S. Measured 2026-11-25 over the 370
# records: 258 180 characters of `quote`, of which 158 065 sit inside guillemets
# and 100 115 - 39% - are our own connective prose.
#
# THIS GUARD WAS FIRST WRITTEN ON THE FIELD, and that was the wrong object. On
# the field the corpus looks like it has drifted from its own rule: median 599
# characters, 231 records past 500, the longest 2 817. On the fragment - the unit
# that copyright actually attaches to - it has not drifted at all: 3 008
# fragments, median 39 characters, against the 70 of the worked example in
# docs/CONTRIBUTING.md (first written here as 88, remeasured). The field-length version would have failed 231 records
# that were never at fault, and would still have let a single 2 000-character
# panel through inside a longer account. The ceiling is on ONE FRAGMENT, because
# one fragment is one taking.
#
# It does not settle the licence question, and nothing about length can: citing
# is not licensing. See database/vocabulary/sources-and-redistribution.json.
QUOTED = re.compile(r"\u00ab\s*(.*?)\s*\u00bb", re.S)
QUOTE_FRAGMENT_MAX = 300

# A NEIGHBOUR ALIAS MUST NOT NAME A DEVICE THAT HAS ITS OWN RECORD. The three
# relations do different work: a SPELLING is this same object written another
# way, an EDITION is a variant no fact yet separates, and a NEIGHBOUR is a
# DIFFERENT PRODUCT resolved here only because nothing else holds it. So the
# moment that product gets a record, the alias stops being a fallback and
# becomes a misdirection: a matcher reading it resolves the other product's
# name to THIS record and asserts this record's figures for it.
#
# Written 2026-11-25 after doing it twice in one batch. bryston/bda-3 listed
# « BDA-3.14 » as a neighbour and bryston/bda-3-14 listed « BDA-3 », while both
# records existed - so either name resolved to whichever file was read first,
# and the BDA-3's figures omit the streamer's 192 kHz ceiling entirely. No
# existing check could see it: aliases live in identity, where the evidence rule
# does not reach, and the duplicate-brand guard looks at brand files.
#
# THE EXEMPTION IS NOT AN ESCAPE HATCH BUT THE MAIN CASE for generic identities.
# chord/generique carries one USB id across several products and names Qutest and
# Dave as neighbours ON PURPOSE: the point of that record is to say the id does
# not identify a product, and the neighbours are what it does not resolve to.
# A record whose model is "generique" or "unknown" is therefore passed over.
GENERIC_MODELS = {"generique", "unknown"}

# NO DEVICE RECORD UNDER A BRAND THAT HAS BEEN REFUSED. Written 2026-11-25 in
# the evening, after writing two of them.
#
# The decision lives in database/vocabulary/sources-and-redistribution.json,
# under _REGISTER_OF_REFUSALS, and that file is the authority. But a brand file
# is where anyone asks "may I harvest this maker?", and THE TWO LAYERS HAD
# DRIFTED: 26 brands in the register, 17 carrying a `_refused` key, NINE silent -
# Okto Research among them. Its terms had been read at /tc.htm and refused at
# 14:53, verdict DISCARDED, the entry naming the very input row that was thrown
# away; two records were written against it at 16:56 by someone who had checked
# for `_refused` in database/brands/*.json and found nothing. The remote is
# public and empty, so the first push would have published them.
#
# The guard therefore reads the layer a harvester actually reads, and the nine
# silent files were given a relay key the same evening. It needs no mapping
# between register keys and brand ids - a mapping would be the fragile part, and
# a guard that has to guess which file a register entry means is a guard that
# will one day guess wrong.


def load(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        errors.append("%s: not valid JSON (%s)" % (rel(path), e))
        return None


def rel(p):
    return os.path.relpath(p, DB)


def find_nulls(obj, path=""):
    """null is not a value here. It carried two opposite meanings at once."""
    if obj is None:
        return [path or "(root)"]
    out = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            out += find_nulls(v, "%s.%s" % (path, k))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            out += find_nulls(v, "%s[%d]" % (path, i))
    return out


# --- the field registry ------------------------------------------------------
# Every field a claim asserts must be registered in schemas/fields.json. Without
# this, a typo invents a field, nobody notices, and the value is silently never
# read: it is exactly how five fields came to exist that the catalogue's own list
# did not name.
REGISTRY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..",
                        "schemas", "fields.json")
registry = {}
if os.path.exists(REGISTRY):
    registry = (load(REGISTRY) or {}).get("fields", {})
else:
    errors.append("schemas/fields.json is missing. Nothing can check that a claim "
                  "asserts a field that exists")


def check_field(where, name, scope):
    key = name if scope == "device" else "inputs." + name
    entry = registry.get(key)
    if entry is None:
        errors.append("%s: field %r is not in schemas/fields.json. Register it — with "
                      "its type and what it means — or correct the spelling"
                      % (where, key))
        return
    if entry.get("deprecated"):
        warnings.append("%s: field %r is deprecated — %s"
                        % (where, key, entry.get("description", "")[:80]))


def _noyau_de_marque(nom):
    """Le nom d'un fabricant, reduit a ce qui l'identifie.

    La garde sur le nom EXACT a trouve trois doublons le 2026-11-25 et en a
    laisse trois autres passer, parce que leurs noms different: « Apogee
    Digital » contre « Apogee Electronics », « MOTU » contre « MOTU (Mark of
    the Unicorn) », « Pioneer » contre « Pioneer Electronics ». Un nom exact
    repete est une certitude; un noyau repete est une forte presomption, donc
    l'un est une erreur et l'autre un avertissement. Mesure au moment de
    l'ajout: 3 collisions sur 324 fichiers, et les 3 etaient reelles.
    """
    s = (nom or "").lower()
    s = re.sub(r"\(.*?\)", " ", s)
    s = re.sub(r"\b(audio|electronics|technology|technologies|labs|laboratories|"
               r"systems|system|digital|acoustics|sound|studio|inc|ltd|llc|gmbh|"
               r"co|corp|company|the|and|of|international|group|design|designs)\b",
               " ", s)
    return re.sub(r"[^a-z0-9]", "", s)


brands, families, ifaces = set(), set(), set()
_noms_de_marque = {}
_noyaux_de_marque = {}
for name, bucket in (("brands", brands), ("chip-families", families),
                     ("interfaces", ifaces)):
    d = os.path.join(DB, name)
    if not os.path.isdir(d):
        errors.append("missing directory: %s" % name)
        continue
    for f in sorted(os.listdir(d)):
        if not f.endswith(".json"):
            continue
        entry = load(os.path.join(d, f))
        if entry is None:
            continue
        for where in find_nulls(entry, os.path.join(name, f)):
            errors.append("null at %s. Leave the key out, or write \"unknown\"" % where)
        bucket.add(entry.get("id") or f[:-5])
        if name == "brands":
            # TWO BRAND FILES FOR ONE MAKER pass every other check. On 2026-11-25 a
            # script that could not find cambridge.json invented cambridge-audio.json
            # beside it, with the same name and a different id, and nothing noticed:
            # the mutant suite tests that a RECORD cites a brand that exists, not that
            # a brand file is cited by anything, and most brand files here are census
            # entries with no records at all - so "cited by nobody" cannot be the
            # guard. A repeated display name can.
            nom_affiche = (entry.get("name") or "").strip().lower()
            if nom_affiche:
                vu = _noms_de_marque.setdefault(nom_affiche, [])
                vu.append(f)
                if len(vu) > 1:
                    errors.append("brands: %s all claim the name %r. One maker, one "
                                  "file: merge them and delete the rest"
                                  % (", ".join(vu), entry.get("name")))
                noyau = _noyau_de_marque(entry.get("name"))
                if len(noyau) >= 4:
                    vus = _noyaux_de_marque.setdefault(noyau, [])
                    # A WARNING PROTECTS NOTHING. This started as one, and the
                    # mutant harness showed why that was useless: it requires a
                    # non-zero exit, so a guard that only warns cannot be
                    # tested, and an untested guard is a guard that will rot.
                    # So it is an error WITH A DOCUMENTED WAY OUT: a brand file
                    # that genuinely shares a normalised name with another
                    # declares it in `_not_the_same_maker_as` and the error
                    # stands down. That key is the escape hatch the warning's
                    # own wording promised ("or say in one of the files why
                    # they are different") and never provided.
                    exempte = entry.get("_not_the_same_maker_as")
                    vus.append({"fichier": f, "nom": entry.get("name"),
                                "exempte": exempte})
                    if len(vus) > 1:
                        if any(v["exempte"] for v in vus):
                            warnings.append(
                                "brands: %s share a normalised name and one of "
                                "them declares they are different makers — %s"
                                % (" and ".join("%s (%r)" % (v["fichier"], v["nom"])
                                                for v in vus),
                                   next(v["exempte"] for v in vus if v["exempte"])))
                        else:
                            errors.append(
                                "brands: %s are probably one maker under two "
                                "names. Merge them — or, if they really are two "
                                "makers, say so in \"_not_the_same_maker_as\" "
                                "in one of the files and this will stand down"
                                % " and ".join("%s (%r)" % (v["fichier"], v["nom"])
                                               for v in vus))

devices = os.path.join(DB, "devices")
n_dev = n_claim = 0
for brand_dir in sorted(os.listdir(devices)) if os.path.isdir(devices) else []:
    bpath = os.path.join(devices, brand_dir)
    if not os.path.isdir(bpath):
        continue
    for dev_dir in sorted(os.listdir(bpath)):
        base = os.path.join(bpath, dev_dir)
        if not os.path.isdir(base):
            continue
        n_dev += 1
        ident_path = os.path.join(base, "identity.json")
        if not os.path.exists(ident_path):
            errors.append("%s: no identity.json" % rel(base))
            continue
        ident = load(ident_path)
        if ident is None:
            continue
        for where in find_nulls(ident, rel(ident_path)):
            errors.append("null at %s. Leave the key out, or write \"unknown\"" % where)
        # THE ID IS THE PATH. One identity, one spelling: the id used to be a flat
        # `holo_may` beside a directory `holo-audio/holo-may`, which is two homes for
        # one key and the exact drift this catalogue keeps paying for elsewhere. The
        # slug is frozen - it is never renamed, a replacement record is created and
        # the old one marked superseded_by - so it had better be derivable.
        attendu = "%s/%s" % (brand_dir, dev_dir)
        if ident.get("id") != attendu:
            errors.append("%s: id is %r but its path says %r. The id IS the path"
                          % (rel(ident_path), ident.get("id"), attendu))
        # An alias says HOW a name relates to this record. Untyped, it silently
        # merged a spelling, an edition and a different product.
        for al in (ident.get("aliases") or []):
            if not isinstance(al, dict) or "text" not in al or al.get("relation") not in ALIAS_RELATIONS:
                errors.append("%s: alias %r must be {text, relation} with relation in %s"
                              % (rel(ident_path), al, ", ".join(sorted(ALIAS_RELATIONS))))
        for f in ("id", "kind", "brand", "model"):
            if not ident.get(f):
                errors.append("%s: identity has no %s" % (rel(ident_path), f))
        if ident.get("kind") and ident["kind"] not in KINDS:
            errors.append("%s: kind %r is not one of %s. The registry covers "
                          "converters and network players"
                          % (rel(ident_path), ident["kind"], ", ".join(sorted(KINDS))))
        if ident.get("brand") not in brands:
            errors.append("%s: brand %r is not in database/brands"
                          % (rel(ident_path), ident.get("brand")))
        # Identity names the device. It must not carry facts, or there would be
        # two places to get the same thing wrong.
        stray = [k for k in ident
                 if not k.startswith("_") and k not in IDENTITY_KEYS]
        if stray:
            errors.append("%s: identity carries %s, which are facts. Facts belong "
                          "in a claim, with their evidence" % (rel(ident_path),
                                                               ", ".join(sorted(stray))))

        cdir = os.path.join(base, "claims")
        claims = sorted(f for f in os.listdir(cdir)
                        if f.endswith(".json")) if os.path.isdir(cdir) else []
        if not claims:
            warnings.append("%s: no claim. The record names a device and asserts "
                            "nothing about it" % rel(base))
        for cf in claims:
            n_claim += 1
            cpath = os.path.join(cdir, cf)
            c = load(cpath)
            if c is None:
                continue
            for where in find_nulls(c, rel(cpath)):
                errors.append("null at %s. Leave the key out, or write \"unknown\""
                              % where)
            src = c.get("source") or {}
            if not src.get("quote"):
                errors.append("%s: a claim with no quoted evidence. A source that "
                              "does not quote the words carrying the fact is an "
                              "address, not evidence" % rel(cpath))
            for frag in QUOTED.findall(src.get("quote") or ""):
                if len(frag) > QUOTE_FRAGMENT_MAX:
                    errors.append(
                        "%s: a quoted fragment of %d characters, past the %d "
                        "ceiling for one quoted fragment. Evidence is the words "
                        "carrying the fact, not the panel around them. Keep the "
                        "line that states the figure and drop the rest: "
                        "\u00ab %s\u2026 \u00bb"
                        % (rel(cpath), len(frag), QUOTE_FRAGMENT_MAX,
                           " ".join(frag.split())[:70]))
            if not src.get("kind"):
                errors.append("%s: the source does not say what kind it is" % rel(cpath))
            # A CONTRIBUTION CANNOT PREDATE THE PAGE IT QUOTES. Written
            # 2026-11-25, after the defect it describes had been repaired rather
            # than before - which is the only order that works. `ecrire_lot.py`
            # carried `"submitted_on": "2026-11-24"` HARDCODED, one line below a
            # comment explaining that a frozen `read_on` had already stamped 146
            # claims with a false date. The same defect, directly beneath its own
            # correction, and it stamped 211 of 374 claims - 56% of the corpus -
            # as submitted the day BEFORE their source was read. Both fields are
            # computed now, so this guard will never fire on the generator's
            # output; it exists for contributions that arrive by hand or by pull
            # request, where a typed date is the likeliest thing to be wrong.
            #
            # It is written AFTER the 211 were corrected, deliberately. A guard
            # added before the repair would have put the verifier in the red on
            # existing data, and a red verifier that everyone learns to ignore is
            # worse than no guard at all.
            sur, rdr = c.get("submitted_on"), src.get("read_on")
            if sur and rdr and str(sur) < str(rdr):
                errors.append("%s: submitted_on %s precedes the source's read_on "
                              "%s. A contribution cannot be older than the page "
                              "it quotes: fix whichever of the two is wrong"
                              % (rel(cpath), sur, rdr))
            sb = c.get("submitted_by")
            if not sb:
                errors.append("%s: no submitted_by" % rel(cpath))
            elif isinstance(sb, str) and "@" in sb:
                # A CONTRIBUTOR IS A CHOSEN PSEUDONYM OR "anonymous", NEVER AN
                # ADDRESS. Decided 25 November 2026: contributors sign in through
                # the website's own accounts, not GitHub, and the licence consent
                # is recorded there - so the pull request carries a name the
                # contributor picked, and nothing that identifies them. An address
                # in this field would be published in the artefact, mirrored, and
                # kept in every old artefact the mirror holds. It is the one field
                # where a mistake cannot be withdrawn.
                errors.append("%s: submitted_by looks like an email address; it "
                              "must be a chosen pseudonym or \"anonymous\"" % rel(cpath))
            if not (c.get("facts") or c.get("inputs")):
                errors.append("%s: a claim that asserts nothing" % rel(cpath))
            for f in (c.get("facts") or {}):
                if not f.startswith("_"):
                    check_field(rel(cpath), f, "device")
            for iface, blk in (c.get("inputs") or {}).items():
                if iface not in ifaces:
                    errors.append("%s: input %r is not in database/interfaces"
                                  % (rel(cpath), iface))
                for f in blk:
                    if not f.startswith("_"):
                        check_field(rel(cpath), f, "device_input")
            fam = (c.get("facts") or {}).get("family")
            if fam and fam != "unknown" and fam not in families:
                errors.append("%s: chip family %r is not in database/chip-families"
                              % (rel(cpath), fam))

# --- what must not be published ----------------------------------------------
# The seed came from a private catalogue, and a private catalogue carries things
# a public registry must not: a sponsor's unreleased product names, internal
# roadmap, reasoning about one vendor's software. The migration filtered those
# out; this check is what keeps them out once contributions arrive directly and
# the migration is no longer in the path.
FORBIDDEN = [
    (r"\bSendspin\b", "an unreleased product name"),
    (r"\bTune bridge\b", "an unreleased product name"),
    (r"after_instrumentation", "a sponsor's internal roadmap"),
    (r"\bnot yet used\b", "a sponsor's internal roadmap"),
    (r"\d{3,} (?:threads|posts)", "a harvested corpus; cite entries one by one"),
]
for root, _, files in os.walk(DB):
    for f in sorted(files):
        p = os.path.join(root, f)
        try:
            text = open(p, encoding="utf-8").read()
        except Exception:
            continue
        # EVERY occurrence, with its line. re.search reported the first match
        # per pattern per file, so a file holding three leaks showed one: you
        # fixed it, ran again, and found the next. Measured on a file with three
        # occurrences, it named two. Fixing a leak should not be a guessing game
        # played one round at a time.
        for pattern, why in FORBIDDEN:
            for m in re.finditer(pattern, text):
                errors.append("%s:%d: %r must not be published — %s"
                              % (rel(p), text.count("\n", 0, m.start()) + 1,
                                 m.group(0), why))

# --- the figures must match the data --------------------------------------
# Hand-written counts beside the data they describe WILL drift. On 2026-11-24 a
# single afternoon moved them five times, in four files each time, and one wrong
# figure reached a commit message before being caught. The verifier already
# computes every one of them, so from here it also CHECKS them: a count stated
# in the documentation, or a used_on_records in the registry, that disagrees with
# the data is an error and not a stale comment.
#
# What is NOT checked, deliberately: the dated `_state_YYYY_MM_DD` narratives in
# completeness.json. Those are history - they say what was true on a day and keep
# the trail of a number that has been wrong twice. A dated statement is allowed
# to be out of date; that is what the date is for. An UNDATED count is not.
# A NEIGHBOUR THAT HAS ITS OWN RECORD. Needs every identity in hand, so it runs
# as its own pass rather than inside the loop above. See GENERIC_MODELS.
_par_modele = {}
_identites = []
for _b in sorted(os.listdir(devices)) if os.path.isdir(devices) else []:
    _bp = os.path.join(devices, _b)
    if not os.path.isdir(_bp):
        continue
    for _d in sorted(os.listdir(_bp)):
        _ip = os.path.join(_bp, _d, "identity.json")
        if not os.path.exists(_ip):
            continue
        _i = load(_ip) or {}
        if not isinstance(_i, dict) or not _i.get("id"):
            continue
        _identites.append((_ip, _i))
        _m = str(_i.get("model", "")).strip().lower()
        if _m:
            _par_modele.setdefault(_m, []).append(_i["id"])
for _ip, _i in _identites:
    if str(_i.get("model", "")).strip().lower() in GENERIC_MODELS:
        continue
    for _al in (_i.get("aliases") or []):
        if not isinstance(_al, dict) or _al.get("relation") != "neighbour":
            continue
        _cible = [x for x in _par_modele.get(str(_al.get("text", "")).strip().lower(), [])
                  if x != _i["id"]]
        if _cible:
            errors.append(
                "%s: alias %r is typed neighbour, but %s has its own record. A "
                "neighbour resolves a product nothing else holds; once it has a "
                "record the alias sends that product's name to THIS one and "
                "asserts this record's figures for it. Drop the alias and put "
                "the relation in a note, or make the model generic"
                % (rel(_ip), _al.get("text"), ", ".join(sorted(_cible))))

# LA JOINTURE EST LE CHAMP `brand`, PAS LE NOM DU DOSSIER. Une premiere version
# de cette garde devinait l'identifiant de marque depuis le nom du repertoire en
# remplacant les tirets par des soulignes, ce qui marche pour holo-audio et casse
# ailleurs. Le champ `brand` d'identity.json EST l'identifiant, et le
# verificateur le valide deja plus haut contre database/brands.
_refusees = {}
_bdir = os.path.join(DB, "brands")
for _f in sorted(os.listdir(_bdir)) if os.path.isdir(_bdir) else []:
    if not _f.endswith(".json"):
        continue
    _e = load(os.path.join(_bdir, _f)) or {}
    if isinstance(_e, dict) and any(k.startswith("_refused") for k in _e):
        _refusees[_e.get("id") or _f[:-5]] = _f

_sous_refus = {}
for _b in sorted(os.listdir(devices)) if os.path.isdir(devices) else []:
    _bp = os.path.join(devices, _b)
    if not os.path.isdir(_bp):
        continue
    for _d in sorted(os.listdir(_bp)):
        _ip = os.path.join(_bp, _d, "identity.json")
        if not os.path.exists(_ip):
            continue
        _i = load(_ip) or {}
        _m = _i.get("brand")
        if _m in _refusees:
            _sous_refus.setdefault(_m, []).append("%s/%s" % (_b, _d))
for _m, _l in sorted(_sous_refus.items()):
    errors.append(
        "%d record(s) under %r, a brand that is REFUSED. brands/%s carries a "
        "_refused key, and the decision itself is in _REGISTER_OF_REFUSALS in "
        "database/vocabulary/sources-and-redistribution.json. A refused maker's "
        "pages may not be the source of a record: withdraw the record(s), or "
        "withdraw the refusal with the evidence that lifts it. Records: %s"
        % (len(_l), _m, _refusees[_m], ", ".join(_l)))

n_doubt_open = n_doubt_resolved = 0
for brand_dir in sorted(os.listdir(devices)) if os.path.isdir(devices) else []:
    bpath = os.path.join(devices, brand_dir)
    if not os.path.isdir(bpath):
        continue
    for dev_dir in sorted(os.listdir(bpath)):
        dpath = os.path.join(bpath, dev_dir, "open-doubt.json")
        if os.path.exists(dpath):
            d = load(dpath) or {}
            if isinstance(d, dict) and d.get("resolved_on"):
                n_doubt_resolved += 1
            else:
                n_doubt_open += 1

# used_on_records is a figure living INSIDE the data, and the one I corrected by
# hand three times in a day.
compte_reel = {}
for brand_dir in sorted(os.listdir(devices)) if os.path.isdir(devices) else []:
    bpath = os.path.join(devices, brand_dir)
    if not os.path.isdir(bpath):
        continue
    for dev_dir in sorted(os.listdir(bpath)):
        cdir = os.path.join(bpath, dev_dir, "claims")
        if not os.path.isdir(cdir):
            continue
        for cf in sorted(os.listdir(cdir)):
            c = load(os.path.join(cdir, cf)) or {}
            for k in (c.get("facts") or {}):
                if not k.startswith("_"):
                    compte_reel[k] = compte_reel.get(k, 0) + 1
            for blk in (c.get("inputs") or {}).values():
                for k in blk:
                    if not k.startswith("_"):
                        kk = "inputs." + k
                        compte_reel[kk] = compte_reel.get(kk, 0) + 1
_registre_a_corriger = []
for champ, e in sorted(registry.items()):
    declare = e.get("used_on_records")
    if declare is not None and declare != compte_reel.get(champ, 0):
        if FIX:
            _registre_a_corriger.append((champ, declare, compte_reel.get(champ, 0)))
        else:
            errors.append("schemas/fields.json: %s says used_on_records %d, the data says %d"
                          % (champ, declare, compte_reel.get(champ, 0)))
if _registre_a_corriger:
    # Edited as TEXT, one key at a time, so the file keeps its layout and its
    # commentary keys; re-dumping the JSON would rewrite every line of it.
    _rt = open(REGISTRY, encoding="utf-8").read()
    for champ, avant, apres in _registre_a_corriger:
        _cle = re.search(r'"%s"\s*:\s*\{' % re.escape(champ), _rt)
        _val = _cle and re.compile(r'"used_on_records"\s*:\s*%d\b' % avant).search(_rt, _cle.end())
        if not _val:
            errors.append("schemas/fields.json: %s says used_on_records %d, the data says %d"
                          " (--fix could not place it)" % (champ, avant, apres))
            continue
        _rt = _rt[:_val.start()] + '"used_on_records": %d' % apres + _rt[_val.end():]
        fixed.append("schemas/fields.json: %s used_on_records %d -> %d" % (champ, avant, apres))
    open(REGISTRY, "w", encoding="utf-8").write(_rt)

# --- completeness, counted from vocabulary/completeness.json's OWN field list ---
# The figures that went stale were the completeness ones, and they went stale for
# two reasons that have to be fixed together. First, nothing computed them: the
# guard below covered devices, claims, brands, families, interfaces and doubts,
# and not these - the classic blind spot, a guard that does not look where the
# figure lives. Second, and worse, THE README WROTE THEM AS ENGLISH WORDS -
# "Seventeen records are complete", "the other twenty-five" - and every pattern in
# ATTENDU matches (\d+). A spelled-out number was invisible to this guard by
# construction, so even adding the count would not have caught it. Both are closed
# here: the counts are computed from the vocabulary's own list, so the criterion
# lives in one place, and MOTS_NOMBRES below refuses a spelled-out number in front
# of any noun this guard checks.
#
# PROVEN BY HAND, the way the registry guard next door was, because the mutants run
# against a COPY and this check is skipped there (see count_drifts). Run against the
# real repository on 2026-11-25, before the README was corrected, it printed:
#
#   ERROR : README.md:124: says 25 converters, the data says 136
#   ERROR : README.md:127: "Seventeen records" is a figure spelled out; this guard
#           compares digits, so write it in digits
#   ERROR : README.md:106: "twenty-seven devices" is a figure spelled out; this
#           guard compares digits, so write it in digits
#
# Three figures, and only the first was of a kind the old guard could ever have
# caught. The other two had survived three days and several rewrites of the
# paragraphs around them.
#
# And the completeness count itself was proven live on a COPY of the repository
# with "63 records are complete" changed to 41:
#
#   ERROR : README.md:130: says 41 records complete at level 2, the data says 63
def _complet(niveau, faits, entrees, niveaux):
    for champ in niveaux.get(niveau, []):
        if champ == "inputs":
            if not entrees:
                return False
        elif "." in champ:
            k = champ.split(".", 1)[1]
            if not entrees or not all(k in v for v in entrees.values()):
                return False
        elif champ not in faits:
            return False
    return True


_niveaux = {}
_voc = os.path.join(DB, "vocabulary", "completeness.json")
if os.path.exists(_voc):
    _c = load(_voc) or {}
    for _l in _c.get("levels", []):
        _niveaux[_l.get("level")] = _l.get("fields", [])
n_niv2 = n_niv3 = 0
n_kind = {}
for _marque in sorted(os.listdir(os.path.join(DB, "devices"))):
    _dm = os.path.join(DB, "devices", _marque)
    if not os.path.isdir(_dm):
        continue
    for _mod in sorted(os.listdir(_dm)):
        _dossier = os.path.join(_dm, _mod)
        if not os.path.isdir(_dossier):
            continue
        _faits, _entrees = {}, {}
        _cl = os.path.join(_dossier, "claims")
        if os.path.isdir(_cl):
            for _f in sorted(os.listdir(_cl)):
                if not _f.endswith(".json"):
                    continue
                _o = load(os.path.join(_cl, _f)) or {}
                _faits.update(_o.get("facts") or {})
                _entrees.update(_o.get("inputs") or {})
        if _complet(2, _faits, _entrees, _niveaux):
            n_niv2 += 1
        if _complet(3, _faits, _entrees, _niveaux):
            n_niv3 += 1
        _id = load(os.path.join(_dossier, "identity.json")) or {}
        _k = _id.get("kind")
        if _k:
            n_kind[_k] = n_kind.get(_k, 0) + 1

ATTENDU = [
    (r"(\d+) devices", n_dev, "devices"),
    (r"(\d+) claims", n_claim, "claims"),
    (r"(\d+) brands", len(brands), "brands"),
    (r"(\d+) chip families", len(families), "chip families"),
    (r"(\d+) interfaces", len(ifaces), "interfaces"),
    (r"(\d+) open doubts", n_doubt_open, "open doubts"),
    (r"(\d+) resolved", n_doubt_resolved, "resolved doubts"),
    # case-insensitive since 2026-11-25: « Of the 26 records » sat at the head of a
    # sentence for three days and the pattern was anchored on a lower-case « of ».
    (r"of the (\d+) records", n_dev, "records"),
    (r"(\d+) records are complete on what the device accepts", n_niv2,
     "records complete at level 2"),
    (r"(\d+) records are complete on what it does inside", n_niv3,
     "records complete at level 3"),
    (r"(\d+) converters", n_kind.get("dac", 0), "converters"),
    (r"(\d+) network players", n_kind.get("network_player", 0), "network players"),
]

# A spelled-out number in front of a checked noun is refused outright. It cannot be
# compared - that is the point - so the only safe rule is that these figures are
# written in digits. "Seventeen records are complete" survived three days and five
# rewrites of the surrounding paragraph because no pattern could see it.
# "one" and "two" are deliberately NOT in this list. Written out, they are almost
# always quantifiers in a general statement rather than measurements - "two claims
# that contradict each other can coexist" says what CAN happen, not how many there
# are - and a guard that errors on correct prose is a guard someone switches off.
# The cost is named: a real count that happens to be exactly one or two can still
# go stale unseen. Every figure that actually went stale here was three or more.
MOTS_NOMBRES = ("three four five six seven eight nine ten eleven twelve "
                "thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty "
                "thirty forty fifty sixty seventy eighty ninety hundred thousand").split()
NOMS_SURVEILLES = ("devices", "claims", "brands", "chip families", "interfaces",
                   "open doubts", "records", "converters", "network players")
# ONLY against this repository's own database. The mutants run the verifier over a
# COPY with one thing broken, and the documentation describes the real data - so
# checking the docs there would make a mutant fail on this guard instead of the one
# it was written for, and every mutant would then pass for the wrong reason.
RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SA_PROPRE_BASE = os.path.abspath(DB) == os.path.abspath(os.path.join(RACINE, "database"))
for doc in (("README.md", os.path.join("docs", "SCHEMA.md"),
             os.path.join("docs", "CONTRIBUTING.md"), os.path.join("docs", "CONSUMING.md"))
            if SA_PROPRE_BASE else ()):
    chemin = os.path.join(RACINE, doc)
    if not os.path.exists(chemin):
        continue
    texte = open(chemin, encoding="utf-8").read()
    # A figure inside `inline code` is a QUOTATION, not an assertion. The
    # documentation has to be able to quote a wrong number in order to explain it -
    # this very guard's own paragraph in docs/SCHEMA.md quotes the stale
    # "Seventeen records are complete" it was written to catch, and was failed by
    # itself for doing so. Same principle as the `_state_YYYY_MM_DD` narratives in
    # completeness.json, which are history and are deliberately not checked.
    # Backticks are blanked rather than removed, so line numbers stay true.
    # The span may wrap across lines, so newlines inside it are kept and everything
    # else blanked: line numbers in the errors stay true.
    texte = re.sub(r"`[^`]*`",
                   lambda m: "".join("\n" if c == "\n" else " " for c in m.group(0)),
                   texte)
    _a_ecrire = []
    for pattern, vrai, quoi in ATTENDU:
        for m in re.finditer(pattern, texte, re.I):
            if int(m.group(1)) != vrai:
                if FIX:
                    # Offsets are those of the ORIGINAL file: the backtick
                    # blanking above keeps every character in place.
                    _a_ecrire.append((m.start(1), m.end(1), str(vrai), quoi, m.group(1)))
                    continue
                errors.append("%s:%d: says %s %s, the data says %d"
                              % (doc, texte.count("\n", 0, m.start()) + 1,
                                 m.group(1), quoi, vrai))
    if _a_ecrire:
        _orig = open(chemin, encoding="utf-8").read()
        for debut, fin, val, quoi, avant in sorted(_a_ecrire, reverse=True):
            _orig = _orig[:debut] + val + _orig[fin:]
            fixed.append("%s:%d: %s %s -> %s" % (doc, _orig.count("\n", 0, debut) + 1,
                                                 quoi, avant, val))
        open(chemin, "w", encoding="utf-8").write(_orig)
    for mot in MOTS_NOMBRES:
        for nom in NOMS_SURVEILLES:
            for m in re.finditer(r"(?<![\w-])%s(?:-\w+)?\s+%s\b" % (mot, nom), texte, re.I):
                errors.append("%s:%d: \"%s\" is a figure spelled out; this guard "
                              "compares digits, so write it in digits"
                              % (doc, texte.count("\n", 0, m.start()) + 1,
                                 m.group(0)))

print("devices    : %d (%s)" % (n_dev, ", ".join("%s %d" % (k, v)
                                                 for k, v in sorted(n_kind.items()))))
print("complete   : %d at level 2, %d at level 3" % (n_niv2, n_niv3))
print("claims     : %d" % n_claim)
print("brands     : %d, chip families: %d, interfaces: %d"
      % (len(brands), len(families), len(ifaces)))
used = sum(1 for e in registry.values() if e.get("used_on_records"))
planned = sum(1 for e in registry.values() if e.get("planned"))
deprecated = sum(1 for e in registry.values() if e.get("deprecated"))
# The three buckets must ACCOUNT FOR the total, or the line is a figure nobody
# re-checks: it read "23 registered, 17 in use, 5 planned, 0 deprecated" while
# 17 + 5 + 0 is 22, and the field it dropped was the one the registry exists to
# surface - carried by no record and not marked planned either.
unaccounted = len(registry) - used - planned - deprecated
print("fields     : %d registered, %d in use, %d planned, %d deprecated%s"
      % (len(registry), used, planned, deprecated,
         (", %d IN NO BUCKET" % unaccounted) if unaccounted else ""))
for f in fixed:
    print("fixed      :", f)
for w in warnings:
    print("warning    :", w)
for e in errors:
    print("ERROR      :", e)
print("result     : %s" % ("FAIL (%d)" % len(errors) if errors else "ok"))
sys.exit(1 if errors else 0)
