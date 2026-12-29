from datetime import date
import unittest
from forecast import month,project

class ForecastTests(unittest.TestCase):
    def setUp(self):
        self.day=date(2026,12,29)
        self.history={month(self.day,-i):v for i,v in enumerate((9000,200,150,100))}
    def test_rollover(self):
        result=project(220,self.history,self.day,3)
        self.assertEqual(result['purchases'],[0,80,150,150])
        self.assertEqual(result['months'][0],'2027-01-01')
    def test_unverified(self):
        for balance, issues in [(None,[]),(10,['Unmapped UOM'])]:
            self.assertIsNone(project(balance,self.history,self.day,3,issues=issues)['total'])
    def test_zero_month(self):
        self.assertEqual(project(0,{month(self.day,-1):10},self.day,3)['demand'],4)
    def test_deficit(self):
        self.assertEqual(project(-1.5,self.history,self.day,3)['purchases'],[152,150,150,150])

    def test_invoice_month_controls_horizon(self):
        result=project(220,self.history,self.day,3,forecast_from=date(2027,1,28))
        self.assertEqual(result['months'],['2027-02-01','2027-03-01','2027-04-01','2027-05-01'])
        self.assertEqual(result['total'],380)
        self.assertEqual(result['purchases'],[0,80,150,150])
    def test_roll_across_year_end(self):
        result=project(30,{},date(2026,10,31),3)
        self.assertEqual(result['months'],['2026-11-01','2026-12-01','2027-01-01','2027-02-01'])
