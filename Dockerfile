FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY models ./models
COPY pdn ./pdn
COPY predict.py .
# сборка упадёт здесь, а не у проверяющих, если в образе чего-то не хватает: правила, NER и морфология, OCR
RUN python -c "from predict import predict_text; from pdn.pages import _ocr; assert len(predict_text('ИНН 7707083893, Иванов Иван Иванович')) == 4; _ocr()"
CMD ["python", "predict.py", "--input", "/data/input", "--output", "/data/output"]
