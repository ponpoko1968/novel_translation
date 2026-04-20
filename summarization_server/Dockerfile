# NVIDIA GPU (Linux) 用 summarization server
# ベースイメージ: vllm公式イメージ (CUDA・vllm同梱)
FROM vllm/vllm-openai:latest

WORKDIR /app

ENV PYTHONUNBUFFERED=1

RUN pip install --no-cache-dir \
    fastapi \
    uvicorn[standard]

COPY summarization_server_vllm.py /app/summarization_server_vllm.py

EXPOSE 8001

ENTRYPOINT ["python3"]
CMD ["summarization_server_vllm.py"]
