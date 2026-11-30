import unittest
import pandas as pd
from research.bankruptcy.labels import label_dataset, split_dataset


class LabelsTest(unittest.TestCase):
    def test_event_and_censoring(self):
        raw = pd.DataFrame([
            ('A','failed',2005),('A','failed',2006),
            ('B','alive',2005),('B','alive',2006),
            ('C','alive',2005),('C','alive',2007),
            ('D','failed',2018),
        ],columns=['company_name','status_label','year'])
        result = label_dataset(raw).set_index(['company_name','year'])
        self.assertEqual(result.loc[('A',2005),'target'],0)
        self.assertEqual(result.loc[('A',2006),'target'],1)
        self.assertTrue(pd.isna(result.loc[('B',2006),'target']))
        self.assertTrue(pd.isna(result.loc[('C',2005),'target']))
        self.assertFalse(result.loc[('D',2018),'primary_eligible'])
        shuffled = label_dataset(raw.sample(frac=1,random_state=42))
        pd.testing.assert_frame_equal(label_dataset(raw),shuffled)

    def test_duplicates_and_labels_rejected(self):
        raw = pd.DataFrame([('A','failed',2005)]*2,columns=['company_name','status_label','year'])
        with self.assertRaises(ValueError): label_dataset(raw)
        raw.loc[1,'year']=2006
        raw.loc[1,'status_label']='alive'
        with self.assertRaises(ValueError): label_dataset(raw)

    def test_temporal_splits(self):
        raw=pd.DataFrame([('A','alive',y) for y in range(1999,2019)],columns=['company_name','status_label','year'])
        parts=split_dataset(label_dataset(raw))
        self.assertLess(parts['train'].target_year.max(),parts['validation'].year.min())
        self.assertLess(parts['validation'].target_year.max(),parts['test'].year.min())
        self.assertNotIn(2012,parts['train'].target_year.values)
        self.assertNotIn(2019,parts['test'].target_year.values)

if __name__=='__main__': unittest.main()
