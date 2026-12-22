FROM busybox:stable
COPY README.md /probe/README.md
CMD ["cat", "/probe/README.md"]
