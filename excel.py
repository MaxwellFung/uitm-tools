from io import BytesIO
from xml.sax.saxutils import escape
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
    output = BytesIO()
    with ZipFile(output, "w", ZIP_DEFLATED) as workbook:
        workbook.writestr("[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>')
        workbook.writestr("_rels/.rels", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        workbook.writestr("xl/workbook.xml", f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="{sheet_name}" sheetId="1" r:id="rId1"/></sheets></workbook>')
        workbook.writestr("xl/_rels/workbook.xml.rels", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>')
        workbook.writestr("xl/worksheets/sheet1.xml", sheet)
    return output.getvalue()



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
