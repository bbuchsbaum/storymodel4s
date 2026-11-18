package storymodel4s.align

/** JVM-only executable witness for the calibration primitives at the pinned source revision. */
object CalibrationWitness:
  private def right[A](value: Either[AlignError, A]): A = value.fold(error => sys.error(error.message), identity)

  private def number(value: Double): String = java.lang.Double.toString(value)

  private def jsonArray[A](values: Iterable[A])(render: A => String): String =
    values.iterator.map(render).mkString("[", ",", "]")

  private def metricJson(probabilities: Vector[Double], labels: Vector[Boolean]): String =
    val brier = right(Brier.compute(probabilities, labels))
    val nll = right(Nll.compute(probabilities, labels))
    val equalWidth = right(Ece.compute(probabilities, labels, bins = 10, EceBinning.EqualWidth))
    val equalMass = right(Ece.compute(probabilities, labels, bins = 10, EceBinning.EqualMass))
    s"{\"brier\":${number(brier)},\"nll\":${number(nll)},\"eceEqualWidth\":${number(equalWidth)},\"eceEqualMass\":${number(equalMass)}}"

  def main(args: Array[String]): Unit =
    val scores = (0 until 200).toVector.map(i => (i + 0.5) / 200.0)
    val labels = scores.zipWithIndex.map { case (score, i) =>
      val trueProbability = 0.5 + 0.3 * (score - 0.5) * 2
      ((i * 37) % 100) / 100.0 < trueProbability
    }
    val temperature = right(TemperatureScaling.fit(scores, labels))
    val platt = right(PlattScaling().fit(scores, labels))
    val testScores = Vector(0.05, 0.2, 0.5, 0.8, 0.95)
    val noInformationTemperature = right(TemperatureScaling.fit(Vector(0.5, 0.5), Vector(true, false)))
    val stories = Vector("a", "b", "a", "c", "b").map(storymodel4s.core.StoryId.unsafe)
    val folds = LeaveStoryOut.folds(stories)
    val empty = Vector.empty[Double]
    val emptyLabels = Vector.empty[Boolean]
    val ttff = right(Ece.compute(Vector.fill(4)(0.5), Vector(true, true, false, false), bins = 2, EceBinning.EqualMass))
    val tftf = right(Ece.compute(Vector.fill(4)(0.5), Vector(true, false, true, false), bins = 2, EceBinning.EqualMass))

    require(right(Brier.compute(empty, emptyLabels)) == 0.0)
    require(right(Nll.compute(empty, emptyLabels)) == 0.0)
    require(right(Ece.compute(empty, emptyLabels, binning = EceBinning.EqualWidth)) == 0.0)
    require(right(Ece.compute(empty, emptyLabels, binning = EceBinning.EqualMass)) == 0.0)
    require(ttff == 0.5)
    require(tftf == 0.0)
    require(ttff != tftf)

    val foldsJson = jsonArray(folds) { fold =>
      s"""{"heldOut":"${fold.heldOut.value}","train":${jsonArray(fold.train)(_.toString)},"test":${jsonArray(fold.test)(_.toString)}}"""
    }
    val output =
      s"""{"sourceRevision":"55f022fbf66f6b2be8e74f1ed65dedb45d7a5c36","scores":${jsonArray(scores)(number)},"labels":${jsonArray(labels)(_.toString)},"testScores":${jsonArray(testScores)(number)},"models":{"temperature":{"name":"${temperature.name}","metrics":${metricJson(scores.map(temperature(_).value), labels)},"predictions":${jsonArray(testScores.map(temperature(_).value))(number)}},"platt":{"name":"${platt.name}","metrics":${metricJson(scores.map(platt(_).value), labels)},"predictions":${jsonArray(testScores.map(platt(_).value))(number)}}},"noInformationTemperature":{"scores":[0.5,0.5],"labels":[true,false],"name":"${noInformationTemperature.name}","predictionAt0_8":${number(noInformationTemperature(0.8).value)}},"rawMetrics":${metricJson(scores, labels)},"emptyMetrics":${metricJson(empty, emptyLabels)},"leaveStoryOut":$foldsJson,"equalMassTieOrder":{"scores":[0.5,0.5,0.5,0.5],"bins":2,"ttff":{"labels":[true,true,false,false],"ece":${number(ttff)}},"tftf":{"labels":[true,false,true,false],"ece":${number(tftf)}}}}"""
    println(output)
