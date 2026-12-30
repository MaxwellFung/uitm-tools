from datetime import date
from decimal import Decimal
from io import BytesIO
import re
from textwrap import wrap
from typing import NamedTuple
from xml.sax.saxutils import escape, quoteattr
from zipfile import ZIP_DEFLATED, ZipFile


def excel_column(number):
    result = ""
    while number:
        number, remainder = divmod(number - 1, 26)
        result = chr(65 + remainder) + result
    return result


def stock_xlsx(headers, rows, sheet_name="Stock Forecast"):
    all_rows = [headers, *rows]
    sheet_rows = []
    for row_number, row in enumerate(all_rows, 1):
        cells = []
        for column_number, value in enumerate(row, 1):
            reference = f"{excel_column(column_number)}{row_number}"
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                cell = f'<c r="{reference}"><v>{value}</v></c>'
            elif value is None:
                cell = f'<c r="{reference}"/>'
            else:
                cell = f'<c r="{reference}" t="inlineStr"><is><t xml:space="preserve">{escape(str(value))}</t></is></c>'
            cells.append(cell)
        sheet_rows.append(f'<row r="{row_number}">{"".join(cells)}</row>')
    last_column = excel_column(len(headers))
    columns = ''
    if headers[0]=='Supplier / Principal':
        columns=('<cols><col min="1" max="1" width="34" customWidth="1"/>'
                 '<col min="2" max="2" width="19" customWidth="1"/>'
                 '<col min="3" max="3" width="44" customWidth="1"/></cols>')
    sheet = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f'<dimension ref="A1:{last_column}{len(all_rows)}"/><sheetViews><sheetView workbookViewId="0">'
        '<pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>'
        f'{columns}<sheetData>{"".join(sheet_rows)}</sheetData><autoFilter ref="A1:{last_column}{len(all_rows)}"/></worksheet>'
    )
    return _xlsx([(sheet_name, sheet)])


_XML = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
_MAIN = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
_REL = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
_PACKAGE = 'http://schemas.openxmlformats.org/package/2006'
_MIME = 'application/vnd.openxmlformats-officedocument.spreadsheetml.'


def _xlsx(sheets, styles=None):
    """Package one or more worksheets using only the installed Windows runtime."""
    output = BytesIO()
    with ZipFile(output, "w", ZIP_DEFLATED) as book:
        types = [f'<Override PartName="/xl/workbook.xml" ContentType="{_MIME}sheet.main+xml"/>']
        links, tabs = [], []

        def part(name, kind, xml):
            types.append(f'<Override PartName="/xl/{name}" ContentType="{_MIME}{kind}+xml"/>')
            links.append(f'<Relationship Id="rId{len(links)+1}" Type="{_REL}/{kind}" Target="{name}"/>')
            book.writestr('xl/' + name, xml)

        for i, (name, xml) in enumerate(sheets, 1):
            tabs.append(f'<sheet name={quoteattr(name)} sheetId="{i}" r:id="rId{i}"/>')
            part(f'worksheets/sheet{i}.xml', 'worksheet', xml)
        if styles:
            part('styles.xml', 'styles', styles)
        book.writestr('[Content_Types].xml', _XML + f'<Types xmlns="{_PACKAGE}/content-types">'
                      '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                      '<Default Extension="xml" ContentType="application/xml"/>' + ''.join(types) + '</Types>')
        rels = _XML + f'<Relationships xmlns="{_PACKAGE}/relationships">'
        book.writestr('_rels/.rels', rels + f'<Relationship Id="rId1" Type="{_REL}/officeDocument" '
                      'Target="xl/workbook.xml"/></Relationships>')
        book.writestr('xl/workbook.xml', _XML + f'<workbook xmlns="{_MAIN}" xmlns:r="{_REL}">'
                      '<sheets>' + ''.join(tabs) + '</sheets></workbook>')
        book.writestr('xl/_rels/workbook.xml.rels', rels + ''.join(links) + '</Relationships>')
    return output.getvalue()


# An export is a snapshot. Only internally constructed totals can be formulas.
class Formula(NamedTuple):
    expression: str
    cached: Decimal | int


def _report_styles():
    fonts = [('233453', 10, ''), ('162E60', 15, '<b/>'), ('FFFFFF', 10, '<b/>'),
             ('173B6A', 10, '<b/>'), ('52607B', 10, '<i/>'), ('8B4405', 10, '<b/>')]
    fills = ['193766', 'DBE9FA', 'F3F7FC', 'FFF0D9']
    formats = ['#,##0.00;[Red](#,##0.00);0.00', '0.00##%', 'dd mmm yyyy', '0.00##"×"', '0.00%']
    xml = [_XML, f'<styleSheet xmlns="{_MAIN}"><numFmts count="{len(formats)}">']
    for i, fmt in enumerate(formats, 164):
        xml.append(f'<numFmt numFmtId="{i}" formatCode={quoteattr(fmt)}/>')
    xml.append(f'</numFmts><fonts count="{len(fonts)}">')
    for color, size, emphasis in fonts:
        xml.append(f'<font>{emphasis}<sz val="{size}"/><color rgb="FF{color}"/><name val="Arial"/></font>')
    xml.append(f'</fonts><fills count="{len(fills)+2}"><fill><patternFill patternType="none"/></fill>'
               '<fill><patternFill patternType="gray125"/></fill>')
    for color in fills:
        xml.append(f'<fill><patternFill patternType="solid"><fgColor rgb="FF{color}"/>'
                   '<bgColor indexed="64"/></patternFill></fill>')
    xml.append('</fills><borders count="2"><border/><border><right style="thin">'
               '<color rgb="FFFFFFFF"/></right></border></borders>'
               '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>')
    # font, fill, number format
    specs = {'text': (0,0,0), 'title': (1,0,0), 'heading': (2,2,0), 'section': (3,3,0),
             'note': (4,0,0), 'review': (5,5,0), 'metric': (3,3,164), 'count': (3,3,0),
             'money': (0,0,164), 'percent': (0,0,165), 'date': (0,0,166), 'factor': (0,0,167),
             'strong': (3,0,164), 'ratio': (0,0,168), 'status': (0,0,0), 'flag': (5,5,0), 'prose': (0,0,0)}
    specs.update({name+'Alt': (font,4,fmt) for name,(font,fill,fmt) in specs.items()
                  if fill==0 and name not in ('note','title','prose')})
    xml.append(f'<cellXfs count="{len(specs)}">')
    for name,(font,fill,fmt) in specs.items():
        header = name=='heading'
        align = ''
        if header or name in ('status','statusAlt','flag') or fmt==166:
            align = ' horizontal="center"'
        elif fmt:
            align = ' horizontal="right" indent="1"'
        wrap_text = int(not fmt and name!='title')
        xml.append(f'<xf xfId="0" fontId="{font}" fillId="{fill}" numFmtId="{fmt}" borderId="{int(header)}" '
                   'applyFont="1" applyFill="1" applyNumberFormat="1" applyAlignment="1" applyBorder="1">'
                   f'<alignment vertical="center" wrapText="{wrap_text}"{align}/></xf>')
    xml.append('</cellXfs><cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/>'
               '</cellStyles></styleSheet>')
    return ''.join(xml), {key:i for i,key in enumerate(specs)}


_STYLES, _STYLE_ID = _report_styles()
_INVALID_TEXT = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]')


def _cell(ref, value, style):
    tag = f'<c r="{ref}" s="{_STYLE_ID[style]}"'
    if value is None or value=='':
        return tag + '/>'
    if isinstance(value, Formula):
        return tag + f'><f>{escape(value.expression)}</f><v>{value.cached}</v></c>'
    if isinstance(value, date):
        value = (value-date(1899,12,30)).days
    if isinstance(value, (int,float,Decimal)):
        return tag + f'><v>{value}</v></c>'
    text = escape(_INVALID_TEXT.sub('',str(value)))
    return tag + f' t="inlineStr"><is><t xml:space="preserve">{text}</t></is></c>'


class ReportSheet:
    """One report tab with optional frozen headings and a bounded filter area."""
    def __init__(self, name, widths, title, *, freeze=(0,0), span=None):
        self.name = name
        self.widths = widths
        self.span = span or len(widths)
        self.freeze = freeze
        self.rows, self.merges = [], []
        self.filter_range = ''
        self.row([], height=8)
        self.line(title, 'title', height=29)

    def line(self, text, style='note', height=19):
        # Limit long notes to readable lines, including user-defined lists and memos.
        width = int(sum(self.widths[:self.span]) * .94)
        for paragraph in str(text).split('\n'):
            # Keep a note together and split only if it would exceed Excel's row height.
            for part in wrap(paragraph,width*16,replace_whitespace=False,break_on_hyphens=False) or ['']:
                n = len(self.rows)+1
                self.merges.append(f'<mergeCell ref="A{n}:{excel_column(self.span)}{n}"/>')
                lines = len(wrap(part,width))
                self.row([part], ['prose' if style=='text' else style], height=max(height,5+14*lines), fit=False)

    def section(self, label):
        self.row([], height=8)
        self.line(label,'section',23)

    def header(self, labels, *, count=0, freeze_columns=0):
        n = len(self.rows)+1
        self.row(labels,['heading']*len(labels),height=28)
        if count:
            self.filter_range = f'A{n}:{excel_column(len(labels))}{n+count}'
            self.freeze = (freeze_columns,n)

    def row(self, values, styles=(), *, height=20, fit=True):
        n = len(self.rows)+1
        cells = []
        for i,value in enumerate(values):
            style = styles[i] if i<len(styles) else 'text'
            if n%2==0 and style+'Alt' in _STYLE_ID:
                style += 'Alt'
            if fit and isinstance(value,str) and len(value)>self.widths[i]*.75:
                width = max(1,int((self.widths[i]-2)*.84))
                lines = sum(max(1,len(wrap(part,width))) for part in value.split('\n'))
                height = max(height, min(400, 6+lines*14))
            cells.append(_cell(excel_column(i+1)+str(n),value,style))
        self.rows.append(f'<row r="{n}" ht="{height}" customHeight="1">' + ''.join(cells) + '</row>')

    def xml(self):
        x,y = self.freeze
        pane = ''
        if x or y:
            active = 'bottomRight' if x and y else 'bottomLeft' if y else 'topRight'
            pane = (f'<pane xSplit="{x}" ySplit="{y}" topLeftCell="{excel_column(x+1)}{y+1}" '
                    f'activePane="{active}" state="frozen"/>')
        columns = ''.join(f'<col min="{i}" max="{i}" width="{w}" customWidth="1"/>'
                          for i,w in enumerate(self.widths,1))
        filt = f'<autoFilter ref="{self.filter_range}"/>' if self.filter_range else ''
        merges = f'<mergeCells count="{len(self.merges)}">' + ''.join(self.merges) + '</mergeCells>'
        return (_XML + f'<worksheet xmlns="{_MAIN}"><sheetPr><pageSetUpPr fitToPage="1"/></sheetPr>'
                f'<dimension ref="A1:{excel_column(len(self.widths))}{len(self.rows)}"/>'
                f'<sheetViews><sheetView workbookViewId="0" showGridLines="0">{pane}</sheetView></sheetViews>'
                f'<cols>{columns}</cols><sheetData>' + ''.join(self.rows) + '</sheetData>' + filt + merges +
                '<pageSetup orientation="landscape" fitToWidth="1" fitToHeight="0"/></worksheet>')


def report_xlsx(sheets):
    return _xlsx(((sheet.name, sheet.xml()) for sheet in sheets), _STYLES)



def export_plan(plan):
    headers = ['Supplier / Principal','Code','Product','Unit',*plan['history'],'Sales total','Monthly average',
               'Price AUD','Price source','WH11','Incoming','Pending','Balance','Months covered','Buffer months',
               'Buffer units',*plan['months'],'6-mo new PO qty','Amount AUD','Warnings',
               'Source','As of','Latest invoice']
    rows = []
    for r in plan['rows']:
        rows.append([r['supplier'],r['code'],r['name'],r['unit'],*r['sales'],r['total'],r['average'],
                     r['price'],r['price_source'],r['stock'],r['incoming'],r['pending'],r['balance'],r['coverage'],
                     plan['buffer'],r['target'],*[m['qty'] for m in r['schedule']],r['units'],r['cost'],
                     ', '.join(r['notes']),plan['source'],plan['asof'],plan['invoice']])
    return stock_xlsx(headers, rows, sheet_name='Chee San Stock Planning')
