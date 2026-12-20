package storymodel4s.recall

import storymodel4s.core.OpaqueId

/** Keep the recall import stable while lower modules use the same opaque identity (ADR 0030). */
val RecallUnitId: storymodel4s.core.detail.RecallUnitId.type = storymodel4s.core.detail.RecallUnitId
type RecallUnitId = storymodel4s.core.detail.RecallUnitId

/** Identifier of a recall-side entity (a referent as the rememberer names it, before any mapping to
  * a source entity).
  */
object RecallEntityId extends OpaqueId("RecallEntityId")
type RecallEntityId = RecallEntityId.T
