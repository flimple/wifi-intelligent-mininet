"""Met à jour la table des matières / champs puis enregistre DOCX + PDF (LibreOffice UNO)."""
import os, sys, time, subprocess, uno
from com.sun.star.beans import PropertyValue

def prop(n, v):
    p = PropertyValue(); p.Name = n; p.Value = v; return p

port = 2099
prof = sys.argv[1]
proc = subprocess.Popen(['soffice', '--headless', '--invisible', '--norestore', '-env:UserInstallation=file://' + prof,
                         '--accept=socket,host=127.0.0.1,port=%d;urp;' % port])
ctx = None
local = uno.getComponentContext()
res = local.ServiceManager.createInstanceWithContext('com.sun.star.bridge.UnoUrlResolver', local)
for _ in range(60):
    try:
        ctx = res.resolve('uno:socket,host=127.0.0.1,port=%d;urp;StarOffice.ComponentContext' % port); break
    except Exception:
        time.sleep(0.5)
desk = ctx.ServiceManager.createInstanceWithContext('com.sun.star.frame.Desktop', ctx)
try:
    for path in sys.argv[2:]:
        url = uno.systemPathToFileUrl(os.path.abspath(path))
        doc = desk.loadComponentFromURL(url, '_blank', 0, (prop('Hidden', True),))
        for _ in range(2):
            idx = doc.getDocumentIndexes()
            for i in range(idx.getCount()):
                idx.getByIndex(i).update()
            doc.getTextFields().refresh()
            doc.refresh()
        doc.storeToURL(url, (prop('FilterName', 'MS Word 2007 XML'),))
        doc.storeToURL(uno.systemPathToFileUrl(os.path.abspath(path[:-5] + '.pdf')), (prop('FilterName', 'writer_pdf_Export'),))
        doc.close(True)
        print('ok', path)
finally:
    try: desk.terminate()
    except Exception: pass
    proc.wait(30)
