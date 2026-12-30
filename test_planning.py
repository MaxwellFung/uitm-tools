import unittest
from datetime import date
from planning import calculate_plan, PlanRequest
from preview import sample_plan


class Planning(unittest.TestCase):
    def setUp(self):
        self.source = sample_plan()

    def evaluate(self, **options):
        return calculate_plan(self.source, PlanRequest(**options))

    def test_examples(self):
        p = self.evaluate(search='Demo Diagnostics')
        self.assertEqual(len(p['rows']), 5)
        self.assertEqual(p['months'][0], 'Jan 2027')
        self.assertEqual(p['months'][-1], 'Jun 2027')
        a,b,c,d,_ = p['rows']
        self.assertEqual((a['total'],a['balance'],round(a['coverage'],1)),(136,42,3.4))
        self.assertEqual((d['stock'],d['balance'],round(d['coverage'],1)),(0,36,3.0))
        self.assertEqual(a['units'],57)
        self.assertEqual(a['cost'],712.50)
        self.assertEqual(b['schedule'][0]['supply'],0)
        self.assertEqual(b['schedule'][1]['supply'],30)
        self.assertTrue(all(m['qty']%100==0 for m in c['schedule']))

    def test_zero_unknown_and_orders(self):
        row,missing,backlog = self.evaluate(search='Example supplier')['rows']
        self.assertEqual(row['schedule'][0]['qty'],30)
        self.assertEqual(row['schedule'][1]['demand'],25)
        self.assertEqual(missing['average'],5)
        self.assertEqual((missing['stock'],missing['balance'],missing['units']),(0,0,40))
        self.assertEqual([m['qty'] for m in missing['schedule']],[15,5,5,5,5,5])
        self.assertIsNone(missing['cost'])
        self.assertTrue(any('treated as zero' in note for note in missing['notes']))
        self.assertEqual(backlog['units'],5)
        self.assertIsNone(backlog['coverage'])
        self.assertEqual(self.evaluate(buffer=1)['rows'][5]['schedule'][0]['qty'],20)
        self.assertEqual(self.evaluate(buffer=3)['rows'][5]['schedule'][0]['qty'],40)
        with self.assertRaises(ValueError):
            self.evaluate(buffer=1.5)

    def test_automatic_schedule(self):
        row=self.evaluate()['rows'][0]
        self.assertEqual([m['qty'] for m in row['schedule']], [0,8,12,13,12,12])
        self.assertTrue(all(m['closing']>=row['target'] for m in row['schedule']))
        with self.assertRaises(ValueError):
            self.evaluate(edits={row['code']:{0:100}})

    def test_partial_data(self):
        del self.source['items'][0]['sales'][date(2026,11,1)]
        self.assertIsNone(self.evaluate()['rows'][0]['average'])

    def test_receipts_are_routed_once_before_search(self):
        src, dst = self.source['items'][:2]
        self.source['receipt_map'] = {src['code']: dst['code']}
        self.source['items'] = [src, dst]
        src['incoming'] = {date(2027,2,1): 20, None: 5}
        rows = self.evaluate()['rows']
        self.assertEqual([r['incoming'] for r in rows], [0,55])
        self.assertEqual(rows[1]['schedule'][1]['supply'],50)
        self.assertEqual(rows[1]['pending'],12)
        self.assertEqual(self.evaluate(search=dst['code'])['rows'][0]['incoming'],55)
        self.assertEqual(sum(src['incoming'].values()),25)
        src['unit']='PACK'
        with self.assertRaises(ValueError):
            self.evaluate()
