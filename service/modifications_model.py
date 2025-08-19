from typing import List, Optional

from pydantic import BaseModel, Field


class ChangesByPriority(BaseModel):
    critical: Optional[List[str]] = Field(
        [],
        description="Additions or Removals which are critical. It should be in *rich markdown* format.",
    )
    high_priority: Optional[List[str]] = Field(
        [],
        description="Additions or Removals which are of high priority. It should be in *rich markdown* format.",
    )
    medium_priority: Optional[List[str]] = Field(
        [],
        description="Additions or Removals which are of medium priority. It should be in *rich markdown* format.",
    )
    low_priority: Optional[List[str]] = Field(
        [],
        description="Additions or Removals which are of low priority. It should be in *rich markdown* format.",
    )


class ModificationsModel(BaseModel):
    """
    Ignore simple letter additions and removals and case changes.
    Ignore table additions and removals and figure additions and removals.
    Ignore unimportant additions and removals.
    """

    deadlines: Optional[List[str]] = Field(
        [],
        description="Additions in human-readable *rich markdown* sentences which corresponds to deadlines or anything that needs to tbe done within a timeframe.",
    )
    changes_by_priority: Optional[ChangesByPriority] = Field(
        ChangesByPriority(),
        description="List the Additions and Removals according to different priorities in human-readable *rich markdown* sentences.",
    )
    retroactive: Optional[List[str]] = Field(
        [],
        description="Additions which have any retroactive elements in it. It should sound professional and should be in *rich markdown* format.",
    )
    actions: Optional[List[str]] = Field(
        [],
        description="Additions which include any actions to be performed. It should sound professional and should be in *rich markdown* format.",
    )
