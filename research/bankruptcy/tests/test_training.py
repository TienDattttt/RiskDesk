import unittest
import numpy as np
from sklearn.metrics import fbeta_score,precision_score
from research.bankruptcy.train import choose_threshold


class TrainingTest(unittest.TestCase):
    def test_threshold_matches_exhaustive_including_boundaries_and_ties(self):
        y=np.array([0,1,0,1,1,0]); score=np.array([0,.1,.1,.8,1,1])
        expected=max((fbeta_score(y,score>=t,beta=2,zero_division=0),
                      precision_score(y,score>=t,zero_division=0),t) for t in np.unique(np.r_[0,score,1]))[2]
        self.assertEqual(choose_threshold(y,score),expected)

if __name__=='__main__': unittest.main()
