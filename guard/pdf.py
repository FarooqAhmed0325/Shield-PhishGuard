from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape
from django.http import HttpResponse
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet,ParagraphStyle
from reportlab.lib.pagesizes import A4,landscape
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import SimpleDocTemplate,Paragraph,Spacer,Table,TableStyle
from reportlab.pdfgen import canvas
FONTS=Path(__file__).parent/'assets'/'fonts'
pdfmetrics.registerFont(TTFont('PG',str(FONTS/'DejaVuSans.ttf')))
pdfmetrics.registerFont(TTFont('PG-Bold',str(FONTS/'DejaVuSans-Bold.ttf')))
pdfmetrics.registerFontFamily('PG',normal='PG',bold='PG-Bold',italic='PG',boldItalic='PG-Bold')
GREEN=colors.HexColor('#087F5B');INK=colors.HexColor('#16352B')
def response_pdf(data,filename):return HttpResponse(data,content_type='application/pdf',headers={'Content-Disposition':f'attachment; filename="{filename}"'})
def pdf_document(title,company,details,rows,filename):
    stream=BytesIO();styles=getSampleStyleSheet()
    for style in styles.byName.values():style.fontName='PG';style.textColor=INK
    styles['Title'].fontName='PG-Bold';styles['Title'].fontSize=21;styles['Title'].leading=27
    styles['Normal'].leading=15;styles['Normal'].fontSize=9
    styles['BodyText'].leading=14;styles['BodyText'].fontSize=9
    doc=SimpleDocTemplate(stream,pagesize=A4,rightMargin=38,leftMargin=38,topMargin=40,bottomMargin=40)
    story=[Paragraph(escape(title),styles['Title']),Paragraph(escape(company)+' · Shield PhishGuard',styles['Normal']),Spacer(1,18)]
    for key,value in details:
        story.append(Paragraph('<b>'+escape(str(key))+':</b> '+escape(str(value)),styles['Normal']));story.append(Spacer(1,7))
    if rows:
        story.append(Spacer(1,14))
        wrapped=[[Paragraph(escape(str(v)),styles['BodyText']) for v in row] for row in rows]
        count=len(rows[0]);width=(A4[0]-76)/count
        table=Table(wrapped,colWidths=[width]*count,repeatRows=1,hAlign='LEFT')
        table.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),colors.HexColor('#E7F4ED')),('GRID',(0,0),(-1,-1),.4,colors.HexColor('#D9E2DD')),('VALIGN',(0,0),(-1,-1),'TOP'),('LEFTPADDING',(0,0),(-1,-1),7),('RIGHTPADDING',(0,0),(-1,-1),7),('TOPPADDING',(0,0),(-1,-1),7),('BOTTOMPADDING',(0,0),(-1,-1),7)]))
        story.append(table)
    def footer(c,doc):
        c.setFont('PG',8);c.setFillColor(colors.HexColor('#6F7A74'));c.drawString(38,22,'DigitalPortalOfficial · Confidential');c.drawRightString(A4[0]-38,22,f'Page {doc.page}')
    doc.build(story,onFirstPage=footer,onLaterPages=footer)
    return response_pdf(stream.getvalue(),filename)

def certificate_document(company,participant,course,completed,certificate_id):
    stream=BytesIO();w,h=landscape(A4);c=canvas.Canvas(stream,pagesize=(w,h))
    c.setTitle('PhishGuard certificate of completion')
    c.setFillColor(colors.HexColor('#F4F8F5'));c.rect(0,0,w,h,fill=1,stroke=0)
    c.setStrokeColor(GREEN);c.setLineWidth(2);c.rect(28,28,w-56,h-56,fill=0,stroke=1)
    c.setFillColor(INK);c.rect(28,h-115,w-56,87,fill=1,stroke=0)
    c.setFillColor(colors.white);c.setFont('PG-Bold',18);c.drawString(55,h-65,'Shield PhishGuard')
    c.setFont('PG',10);c.drawString(55,h-88,'SECURITY AWARENESS · DIGITALPORTALOFFICIAL')
    def centered(text,y,size=12,bold=False,color=INK):
        style=ParagraphStyle('cert',fontName='PG-Bold' if bold else 'PG',fontSize=size,leading=size*1.35,textColor=color,alignment=1)
        paragraph=Paragraph(escape(str(text)),style);pw,ph=paragraph.wrap(w-130,90)
        while ph>44 and style.fontSize>8:
            style.fontSize-=1;style.leading=style.fontSize*1.35
            paragraph=Paragraph(escape(str(text)),style);pw,ph=paragraph.wrap(w-130,90)
        paragraph.drawOn(c,65,y-ph)
    centered('Certificate of completion',h-148,28,True)
    centered('Presented to',h-207,11)
    centered(participant,h-233,23,True,GREEN)
    centered('for completing',h-282,11)
    centered(course,h-308,17,True)
    centered(company,h-364,12)
    centered('Completed '+completed,h-397,11)
    centered('Certificate ID: '+str(certificate_id),h-426,8)
    centered('Evidence of course completion. This is not an accredited security qualification.',75,8)
    c.showPage();c.save();return response_pdf(stream.getvalue(),'certificate.pdf')
