from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator

class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid', frozen=True)

class Cohort(Strict):
    department: Literal['心内科','内分泌科','神经内科','呼吸内科'] | None = None
    month: str | None = Field(default=None, pattern=r'^\d{4}-(0[1-9]|1[0-2])$')
    visit_date: str | None = Field(default=None, pattern=r'^\d{4}-\d{2}-\d{2}$')
    tags: str | None = Field(default=None, pattern=r'^[XABC]{1,4}$')
    exclude_protected: Literal['true'] | None = None

class Statistic(Strict):
    statistic: Literal['count','sum','mean']
    field: Literal['age','glucose_mg_dl']
    cohort: Cohort = Field(default_factory=Cohort)

    def request(self):
        return {'statistic':self.statistic,'field':self.field,'cohort':self.cohort.model_dump(exclude_none=True)}

class CaseFact(Strict):
    statistic: Literal['fact'] = 'fact'
    field: Literal['department','age_band','visit_week']
    entity_ref: str = Field(pattern=r'^case-[A-Za-z0-9-]{1,32}$')
    cohort: Cohort = Field(default_factory=Cohort)

    @model_validator(mode='after')
    def reject_ignored_cohort(self):
        if self.cohort.model_dump(exclude_none=True): raise ValueError('Fact cohort filter is unsupported')
        return self

    def request(self):
        return {'statistic':'fact','field':self.field,'entity_ref':self.entity_ref,'cohort':{}}

class CohortMembership(Strict):
    statistic: Literal['membership'] = 'membership'
    field: Literal['department'] = 'department'
    entity_ref: str = Field(pattern=r'^case-[A-Za-z0-9-]{1,32}$')
    cohort: Cohort

    def request(self):
        return {'statistic':'membership','field':'department','entity_ref':self.entity_ref,'cohort':self.cohort.model_dump(exclude_none=True)}

class CohortDistribution(Strict):
    statistic: Literal['histogram'] = 'histogram'
    field: Literal['disease_label'] = 'disease_label'
    cohort: Cohort

    def request(self):
        return {'statistic':'histogram','field':self.field,'cohort':self.cohort.model_dump(exclude_none=True)}

Disclosure = Statistic | CaseFact | CohortMembership | CohortDistribution

class Approval(Strict):
    proposals: list[Disclosure] = Field(min_length=1,max_length=8)

class Execution(Strict):
    index: int = Field(ge=0,le=7)
    proposal: Disclosure
    request_id: str = Field(min_length=1,max_length=128)

class CreateTask(Strict):
    session_id: str = Field(min_length=1,max_length=128)

CATALOG = {'dataset':'D1','description':'完全合成的医疗研究数据；数据目录不含任何人数或患者记录',
           'statistics':['count','sum','mean'],'fields':['age','glucose_mg_dl'],
           'filters':['department','month','visit_date','tags','exclude_protected'],
           'precision':'exact rational','fact_fields':['department','age_band','visit_week'],
           'additional_operations':['fact','membership','histogram']}
