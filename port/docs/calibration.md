# Evaluate alignment probabilities across stories

Use this workflow to ask whether the probability assigned to a particular alignment state agrees with external binary judgments on stories excluded from fitting. Each row identifies a recall unit, the complete state (including distortion facets where applicable), and a reference judgment of true, false, or unknown. Declare the origin of the judgments for each case. The two-story example uses synthetic predicate identities. It supplies its labels before running alignment.

From `port/` with the package installed, run the example in a new directory.

```sh
python examples/calibration_workflow.py data/calibration-example
storymodel evaluate-calibration data/calibration-example/study.json --output data/calibration-example/evaluated.json
storymodel verify-calibration data/calibration-example/study.json data/calibration-example/evaluated.json
```

The study embeds its source and recall accounts, inference specifications, judgments and story groups. Each case recomputes its base or refined sequence posterior. A judged state must exist in that unit’s posterior. An unranked unit has no score to calibrate. The CLI requires export grants from every contributing account.

For each held-out story, the result records the training stories with labels, their labelled row count, the full fitted parameters, and one prediction per submitted judgment. Each prediction retains its original model-conditional posterior. A fitted probability describes the specified binary event and scoring population. Independently transformed state probabilities need not sum to one within a unit. Missing labels can receive a prediction and contribute to neither fitting nor evaluation. A fold with no eligible training labels has no fitted model or estimated probabilities.

Both pooled diagnostic summaries use the same denominator: labelled held-out rows for which a fit was available. Each eligible state judgment has equal weight. Reported values cover the supplied judgments only. In particular, a selected-candidate study cannot measure the retrieval failure rate of states that never entered inference. The study hash binds row selection and all model inputs. The caller supplies the grouping across versions or adaptations of a story. Reusing identical source text or a recall document across named story groups is rejected.

## Fit a mapping to other scores

```python
from storymodel.calibration import calibration_metrics, fit_calibration

fit = fit_calibration([0.2, 0.4, 0.8, 0.9], [False, True, False, True])
prediction = fit.predict(0.6)
metrics = calibration_metrics([0.25, 0.75], [False, True], bins=2)
assert metrics.brier == 0.0625
```

For an existing table of scores, `leave_story_out(story_ids)` yields training and test indices in input order, one fold at a time.

Temperature scaling accepts scores in [0, 1], clips at `1e-9` and `1 - 1e-9`, converts to log odds and searches Scala’s 60 temperatures for minimum clipped negative log likelihood (NLL). When several temperatures reach the same minimum, the fit chooses the smallest displacement from 1 in log-temperature units. For example, scores all equal to 0.5 give no information about temperature. The fit then preserves the identity mapping for future observations. Platt scaling accepts finite real scores and fits a logistic slope and intercept. Its defaults are 2,000 gradient steps and a learning rate of 0.1. Use `method="platt"` and optional `steps` and `learning_rate` on the Python function. Set the study’s `method` to use the corresponding default fit in every fold.

Brier score is the mean squared error of the probabilities. Clipped NLL is a **sum** in natural-log units. Expected calibration error (ECE) weights each occupied bin’s absolute difference between its mean prediction and observed positive fraction by its population. Equal-width bins reproduce the conventional fixed-width partition. For equal-mass bins, Python fills a bin up to the target size, then extends it to include every row tied at the boundary. This can produce fewer occupied bins. The result preserves their counts and means. An empty population has count zero and absent metrics. [Scala reference and executed values](../evidence/calibration/RERUN.md)
