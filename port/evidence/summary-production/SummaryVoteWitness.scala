package storymodel4s.acquire

/** Compare one repeated provider call with a genuinely independent observation. */
object SummaryVoteWitness:
  def main(args: Array[String]): Unit =
    import Fixtures.*
    val first = proposed("amber", 0.5, "obs-a", "reader-1")
    val rival = proposed("cobalt", 0.5, "obs-b", "reader-2")
    val independent = proposed("amber", 0.5, "obs-c", "reader-3")
    def selected(rows: AgentProposal[String]*): String =
      Resolver
        .resolve(ClaimFamily.Summary, bundle(rows.toVector), AcceptancePolicy.Conservative)
        .accepted
        .getOrElse("unresolved")
    println(
      s"""{"equal": "${selected(rival, first)}", "repeated": "${selected(rival, first, first)}", "independent": "${selected(rival, first, independent)}"}"""
    )
