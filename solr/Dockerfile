FROM solr:9.7

# La configuración del core va dentro de la imagen: no depende de compartir carpetas con el host
COPY --chown=solr:solr configsets/briw_es /opt/solr/server/solr/configsets/briw_es

# Crea el core "briw" la primera vez y arranca Solr
CMD ["solr-precreate", "briw", "/opt/solr/server/solr/configsets/briw_es"]
