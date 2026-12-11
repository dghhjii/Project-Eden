"""WCS-R1: detached, typed, deterministic identity binding.

Definitions own their IDs. Only explicit reference positions in existing
contracts may be repaired. Exact typed IDs win; a unique known prefix alias
may be normalized, never a fuzzy name, inferred membership or new entity.
Raw persisted stage products are not mutated.
"""
from copy import deepcopy
from collections import Counter
import re

PREFIXES={
    "faction":("faction_","org_","organization_"),
    "character":("character_","char_","npc_"),
    "location":("location_","loc_"),
    "abstract_market":("abstract_market_","market_"),
    "rights_pool":("rights_pool_","rights_"),
}
KIND_ALIASES={"organization":"faction"}
ID=re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def _rows(value):
    return value if isinstance(value,list) else []


def _mapping(value):
    return value if isinstance(value,dict) else {}


def _stem(kind,value):
    for prefix in PREFIXES.get(kind,()):
        if value.startswith(prefix) and len(value)>len(prefix):
            return value[len(prefix):]
    return value


class Binder:
    def __init__(self,products):
        self.ids={}
        self.ready=set()
        self.changes=[]
        self.issues=[]
        for stage,field,kind in (("3","locations","location"),("4","factions","faction"),("5","characters","character")):
            if stage in products:
                self.ready.add(kind)
                self.ids[kind]=Counter(r["id"] for r in products[stage].get(field,[]) if isinstance(r,dict) and isinstance(r.get("id"),str))
        if "4" in products:
            self.ready.update(("abstract_market","rights_pool"))
            for r in products["4"].get("entities",[]):
                ref=r.get("ref",{})
                if isinstance(ref.get("kind"),str) and isinstance(ref.get("id"),str):
                    self.ids.setdefault(ref["kind"],Counter())[ref["id"]]+=1
        for kind,counts in self.ids.items():
            for key,n in counts.items():
                if n>1:
                    self.issues.append({"path":kind,"code":"duplicate_definition","value":key})

    def issue(self,path,code,value):
        if len(self.issues)<128:
            self.issues.append({"path":path,"code":code,"value":str(value)[:96]})

    def resolve(self,kind,value,path):
        if not isinstance(kind,str) or not isinstance(value,str) or not value or kind not in self.ready and kind not in self.ids:
            return value
        counts=self.ids.get(kind,{})
        if counts.get(value)==1:
            return value
        if value in counts:
            self.issue(path,"duplicate_definition",value)
            return value
        # A real identity of another kind must never be rebound to a different
        # object merely because a similarly named object exists.
        if any(value in rows for k,rows in self.ids.items() if k!=kind):
            self.issue(path,"wrong_kind",value)
            return value
        if not ID.fullmatch(value):
            self.issue(path,"unknown_reference",value)
            return value
        candidates=[key for key,n in counts.items() if n==1 and ID.fullmatch(key)
                    and _stem(kind,key)==_stem(kind,value)
                    and (key!=_stem(kind,key) or value!=_stem(kind,value))]
        if len(candidates)!=1:
            self.issue(path,"ambiguous_reference" if candidates else "unknown_reference",value)
            return value
        if len(self.changes)<128:
            self.changes.append({"path":path,"kind":kind,"from":value,"to":candidates[0]})
        return candidates[0]

    def field(self,row,key,kind,path):
        if isinstance(row,dict) and key in row:
            row[key]=self.resolve(kind,row[key],path+"."+key)

    def items(self,row,key,kind,path):
        if isinstance(row,dict) and isinstance(row.get(key),list):
            old=row[key]
            mark=len(self.changes)
            new=[self.resolve(kind,v,f"{path}.{key}.{i}") for i,v in enumerate(old)]
            if all(isinstance(v,str) for v in new) and len(set(new))<len(set(old)):
                del self.changes[mark:]
                self.issue(path+"."+key,"alias_list_collision",key)
                return
            row[key]=new

    def mapping(self,row,key,kind,path):
        if not isinstance(row,dict) or not isinstance(row.get(key),dict):
            return
        old=row[key]
        mark=len(self.changes)
        pairs=[(self.resolve(kind,k,path+"."+key+"."+k),v) for k,v in old.items()]
        if len({k for k,_ in pairs})!=len(pairs):
            del self.changes[mark:]
            self.issue(path+"."+key,"alias_key_collision",key)
            return
        row[key]=dict(pairs)

    def ref(self,row,path):
        if not isinstance(row,dict) or set(row)!={"kind","id"}:
            return
        kind=row["kind"]
        value=row["id"]
        if not isinstance(kind,str) or not isinstance(value,str):
            return
        if kind in KIND_ALIASES and kind not in self.ids:
            target=KIND_ALIASES[kind]
            resolved=self.resolve(target,value,path+".id")
            if self.ids.get(target,{}).get(resolved)==1:
                row["kind"]=target
                row["id"]=resolved
                if len(self.changes)<128:
                    self.changes.append({"path":path+".kind","kind":target,"from":kind,"to":target})
            return
        self.field(row,"id",kind,path)

    def native_ref_tree(self,row,path):
        """Recognize only explicit typed EntityRef-shaped nodes in native contracts."""
        if isinstance(row,dict):
            if set(row)=={"kind","id"}:
                self.ref(row,path)
            else:
                for k,v in row.items():
                    self.native_ref_tree(v,path+"."+k)
        elif isinstance(row,list):
            for i,v in enumerate(row):
                self.native_ref_tree(v,f"{path}.{i}")

    def market_party(self,row,path):
        for key,kind in (("faction","faction"),("actor","character"),("location_id","location"),
                         ("entitlement_pool","rights_pool"),("source_market","abstract_market"),("use_rights_pool","rights_pool")):
            self.field(row,key,kind,path)
        for key in ("alternates","report_to"):
            self.items(row,key,"character",path)

    def market(self,data,path):
        for key in ("traders","formation_traders","cash_flows"):
            for i,row in enumerate(_rows(data.get(key))):
                self.market_party(row,f"{path}.{key}.{i}")
        for key in ("credit","obligation"):
            self.market_party(data.get(key),path+"."+key)
        if isinstance(data.get("obligations"),dict):
            for k,row in data["obligations"].items():
                self.market_party(row,path+".obligations."+k)
        credit=data.get("credit")
        self.items(credit,"disclosed_sources","abstract_market",path+".credit")
        if isinstance(credit,dict):
            self.field(credit.get("property_pledge"),"pool","rights_pool",path+".credit.property_pledge")
        background=data.get("background")
        if isinstance(background,dict):
            self.market_party(background.get("tax"),path+".background.tax")
        macro=data.get("macro")
        if isinstance(macro,dict):
            self.items(macro,"dependencies","abstract_market",path+".macro")
        for i,row in enumerate(_rows(data.get("imports"))):
            self.field(row,"source","abstract_market",f"{path}.imports.{i}")
        soc=data.get("society")
        if not isinstance(soc,dict):
            return
        self.field(soc,"region_id","location",path+".society")
        self.field(soc.get("ration"),"rights_pool","rights_pool",path+".society.ration")
        for i,row in enumerate(_rows(soc.get("cohorts"))):
            for key in ("holder_faction","income_faction"):
                self.field(row,key,"faction",f"{path}.society.cohorts.{i}")
        for key in ("knowledge","development"):
            self.market_party(soc.get(key),path+".society."+key)
        for i,row in enumerate(_rows(soc.get("projects"))):
            self.market_party(row,f"{path}.society.projects.{i}")
        for i,row in enumerate(_rows(soc.get("named_members"))):
            self.field(row,"actor","character",f"{path}.society.named_members.{i}")
        for i,row in enumerate(_rows(soc.get("migrations"))):
            self.field(row,"destination","abstract_market",f"{path}.society.migrations.{i}")
        for i,row in enumerate(_rows(soc.get("social_mandates"))):
            p=f"{path}.society.social_mandates.{i}"
            self.field(row,"faction","faction",p)
            self.field(row,"rights_pool","rights_pool",p)
            self.mapping(row,"observers","character",p)
            for j,route in enumerate(_rows(_mapping(row).get("routes"))):
                self.field(route,"source","character",f"{p}.routes.{j}")
                self.field(route,"recipient","character",f"{p}.routes.{j}")

    def organization(self,policy,path):
        self.field(policy,"parent_id","faction",path)
        self.mapping(policy,"assignments","character",path)
        gov=policy.get("governance")
        if isinstance(gov,dict):
            self.mapping(gov,"weights","character",path+".governance")
        self.field(policy.get("operating_shift"),"location_id","location",path+".operating_shift")
        for key in ("opportunities","order_opportunities"):
            for name,work in _mapping(policy.get(key)).items():
                p=path+"."+key+"."+name
                self.field(work,"location_id","location",p)
                if isinstance(work,dict):
                    tech=work.get("technology")
                    self.field(tech,"market","abstract_market",p+".technology")
                    self.field(tech,"rights_pool","rights_pool",p+".technology")

    def bind(self,p):
        geo=p.get("3",{})
        for i,row in enumerate(geo.get("locations",[])):
            self.field(row,"parent_location_id","location",f"3.locations.{i}")
            self.items(row,"connections","location",f"3.locations.{i}")
        org=p.get("4",{})
        for i,row in enumerate(org.get("conflicts",[])):
            self.items(row,"sides","faction",f"4.conflicts.{i}")
        for i,row in enumerate(org.get("initial_accounts",[])):
            self.field(row,"entity_id",row.get("entity_kind"),f"4.initial_accounts.{i}")
        m=org.get("mechanics",{})
        if isinstance(m,dict):
            policies=m.get("eden_oae_organizations")
            if isinstance(policies,dict):
                self.mapping(policies,"organizations","faction","4.mechanics.eden_oae_organizations")
                for key,policy in _mapping(policies.get("organizations")).items():
                    if isinstance(policy,dict):
                        self.organization(policy,"4.mechanics.eden_oae_organizations.organizations."+key)
            life=m.get("eden_oae2_lifecycle")
            if isinstance(life,dict):
                self.mapping(life,"roots","faction","4.mechanics.eden_oae2_lifecycle")
                self.native_ref_tree(life,"4.mechanics.eden_oae2_lifecycle")
        for i,entity in enumerate(org.get("entities",[])):
            for component,raw in entity.get("components",{}).items():
                data=raw.get("data")
                if not isinstance(data,dict):
                    continue
                path=f"4.entities.{i}.components.{component}.data"
                if component=="eden_ame_market":
                    self.market(data,path)
                elif component=="eden_urs_rights":
                    self.native_ref_tree(data,path)
                    for k in ("investment_policy","standing_distribution"):
                        self.field(data.get(k),"market","abstract_market",path+"."+k)
                    for term_key,term in _mapping(data.get("terms")).items():
                        self.mapping(term,"npc_values","character",path+".terms."+term_key)
        for i,row in enumerate(p.get("5",{}).get("characters",[])):
            path=f"5.characters.{i}"
            self.items(row,"faction_ids","faction",path)
            for j,day in enumerate(row.get("daily_schedule",[])):
                self.field(day,"location_id","location",f"{path}.daily_schedule.{j}")
        for i,row in enumerate(p.get("5",{}).get("relationships",[])):
            for endpoint in ("source","target"):
                self.field(row,endpoint+"_id",row.get(endpoint+"_kind"),f"5.relationships.{i}")
        opening=p.get("7",{})
        for key in ("player_id","speaker_id"):
            self.field(opening,key,"character","7")
        self.field(opening,"location_id","location","7")
        self.items(opening,"present_ids","character","7")


def bind_products(products):
    """Return an independent projection plus bounded diagnostics."""
    p=deepcopy(products)
    binder=Binder(p)
    binder.bind(p)
    return p,{"changes":binder.changes[:128],"issues":binder.issues[:128]}


def identity_catalogue(products):
    """Compact actual definition IDs for subsequent model stages."""
    binder=Binder(products)
    return {kind:sorted(counts)[:128] for kind,counts in binder.ids.items()}
