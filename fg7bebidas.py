"""
Scraper PARALELO - FG7 Bebidas (V3 - DEFINITIVA)
- Nome limpo sem lixo
- Preço normal + desconto separados
- Tipo de desconto identificado
"""

import requests
from bs4 import BeautifulSoup
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from threading import Lock
from datetime import datetime
import os
import pandas as pd


class FG7BebidasScraper:
    """Scraper paralelo para FG7 Bebidas"""
    
    def __init__(self, max_workers=None):
        """Inicializa o scraper"""
        self.base_url = "https://www.fg7bebidas.com.br"
        self.headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
        }
        
        # Auto-detectar CPUs
        if max_workers is None:
            cpu_count = os.cpu_count() or 4
            self.max_workers = max(1, cpu_count - 1)
            print(f"🔍 CPUs detectadas: {cpu_count}")
            print(f"⚙️  Workers configurados: {self.max_workers} (CPU-1)")
        else:
            self.max_workers = max_workers
        
        self.produtos = []
        self.produtos_vistos = set()
        self.lock = Lock()
        self.fornecedor = 'fg7bebidas'
    
    def extrair_unidade_medida(self, nome_produto):
        """Extrai unidade de medida do nome"""
        match = re.search(r'(\d+\s*(?:[Xx]\s*\d+\s*)?(?:Ml|ML|ml|L|l|g|G|Kg|kg))', nome_produto, re.IGNORECASE)
        return match.group(1).strip() if match else 'NaN'
    
    def extrair_preco(self, preco_texto):
        """Converte texto de preço para float"""
        try:
            preco_limpo = preco_texto.replace('R$', '').strip()
            preco_limpo = preco_limpo.replace('.', '').replace(',', '.')
            return float(preco_limpo)
        except:
            return None
    
    def limpar_nome_produto(self, nome_bruto):
        """Limpa o nome do produto removendo lixo"""
        # Remove padrões indesejados
        nome = nome_bruto
        
        # Remove ratings como "(0)", "(5)", etc
        nome = re.sub(r'\(\d+\)', '', nome)
        
        # Remove preços (R$ seguido de números)
        nome = re.sub(r'R\$\s*[\d.,]+', '', nome)
        
        # Remove textos de desconto
        nome = re.sub(r'à\s*vista', '', nome, flags=re.IGNORECASE)
        nome = re.sub(r'com\s*desconto', '', nome, flags=re.IGNORECASE)
        nome = re.sub(r'Pix\s*-\s*Vindi', '', nome, flags=re.IGNORECASE)
        
        # Remove botões/ações
        nome = re.sub(r'Comprar', '', nome, flags=re.IGNORECASE)
        nome = re.sub(r'Ver produtos', '', nome, flags=re.IGNORECASE)
        nome = re.sub(r'Avise-me quando chegar', '', nome, flags=re.IGNORECASE)
        
        # Remove badges
        nome = re.sub(r'Destaque', '', nome, flags=re.IGNORECASE)
        nome = re.sub(r'Novidade', '', nome, flags=re.IGNORECASE)
        nome = re.sub(r'Oferta termina em:', '', nome, flags=re.IGNORECASE)
        
        # Remove percentuais de desconto
        nome = re.sub(r'\d+%', '', nome)
        
        # Remove "Esse acabou :("
        nome = re.sub(r'Esse acabou.*', '', nome, flags=re.IGNORECASE)
        
        # Remove espaços extras
        nome = ' '.join(nome.split())
        
        return nome.strip()
    
    def normalizar_nome(self, nome):
        """Normaliza nome para deduplicação"""
        return ' '.join(nome.lower().split())
    
    def get_categorias(self):
        """Retorna todas as categorias"""
        estrutura = {
            'Destilados': [
                ('Gin', 'destilado/gin'),
                ('Vodka', 'destilado/vodka'),
                ('Whisky', 'destilado/whisky'),
                ('Tequila', 'destilado/tequila'),
                ('Rum', 'outros-destilados/rum'),
                ('Fernet', 'destilado/fernet'),
                ('Aguardentes e Cachaças', 'outros-destilados/aguardentes-e-cachacas'),
                ('Aperitivos', 'outros-destilados/aperitivos'),
                ('Conhaque', 'outros-destilados/conhaque'),
                ('Sake', 'outros-destilados/sake')
            ],
            'Espumante': [
                ('Champagne', 'espumante/champagne'),
                ('Cava', 'espumante/cava'),
                ('Espumante', 'espumante/espumante'),
                ('Prosecco', 'espumante/prosecco')
            ],
            'Vinho': [
                ('Tinto', 'vinhos/tinto'),
                ('Branco', 'vinhos/brancos'),
                ('Rose', 'vinhos/rose'),
                ('Pinotage', 'vinhos/pinotage'),
                ('Porto', 'vinhos/porto'),
                ('Lambrusco', 'vinho/lambrusco'),
                ('Frisante', 'vinho/frisante')
            ],
            'Drinks Prontos': [
                (None, 'drinks-prontos')
            ],
            'Outras Bebidas Alcoolicas': [
                ('Coquetel', 'outras-bebidas-alcoolicas/coquetel-'),
                ('Pisco', 'outras-bebidas-alcoolicas/pisco'),
                ('Catuaba', 'outras-bebidas-alcoolicas/catuaba-'),
                ('Vermouth', 'outras-bebidas-alcoolicas/vermouth'),
                ('Steinhaeger', 'outras-bebidas-alcoolicas/steinhaeger'),
                ('Licor', 'outras-bebidas-alcoolicas/licor')
            ],
            'Bebidas Nao Alcoolicas': [
                ('Agua', 'aguas-chas-sucos/agua'),
                ('Agua Tonica', 'aguas-chas-sucos/agua-tonica'),
                ('Agua de Coco', 'aguas-chas-sucos/agua-de-coco'),
                ('Chas e Sucos', 'aguas-chas-sucos/cha'),
                ('Wellness', 'wellness'),
                ('Energeticos', 'bebidas-nao-alcoolicas/energeticos'),
                ('Refrigerantes', 'bebidas-nao-alcoolicas/refrigerantes')
            ],
            'Xarope': [
                (None, 'xarope')
            ],
            'Cerveja': [
                (None, 'cerveja')
            ],
            'Diversos': [
                (None, 'diversos')
            ]
        }
        
        categorias = []
        for categoria, subcategorias in estrutura.items():
            for item in subcategorias:
                if isinstance(item, tuple):
                    subcategoria, url_path = item
                else:
                    subcategoria, url_path = None, item
                
                categorias.append({
                    'categoria': categoria,
                    'subcategoria': subcategoria,
                    'url': f"{self.base_url}/{url_path}"
                })
        
        return categorias
    
    def extrair_produtos_pagina(self, url, categoria, subcategoria):
        """Extrai produtos de uma página"""
        produtos_pagina = []
        produtos_pagina_vistos = set()
        
        try:
            response = requests.get(url, headers=self.headers, timeout=10)
            response.raise_for_status()
            soup = BeautifulSoup(response.content, 'html.parser')
            
            # Procurar por links de produtos
            produtos_html = soup.find_all('a', href=lambda x: x and (
                '/gin/' in x or '/vodka/' in x or '/whisky/' in x or 
                '/outros/' in x or '/espumante/' in x or '/vinho/' in x or
                '/destilado/' in x or '/sem-alcool/' in x or '/energeticos/' in x or
                '/aguas-chas-sucos/' in x or '/outras-bebidas-alcoolicas/' in x or
                '/vinhos/' in x or '/outros-destilados/' in x
            ))
            
            for produto_link in produtos_html:
                try:
                    # Extrair nome bruto
                    nome_bruto = None
                    nome_tag = produto_link.find(['h2', 'h3'])
                    if nome_tag:
                        nome_bruto = nome_tag.get_text(strip=True)
                    else:
                        nome_bruto = produto_link.get_text(strip=True)
                    
                    if not nome_bruto or len(nome_bruto) < 3:
                        continue
                    
                    # Limpar nome
                    nome = self.limpar_nome_produto(nome_bruto)
                    
                    if not nome or len(nome) < 3:
                        continue
                    
                    # Deduplicação
                    nome_normalizado = self.normalizar_nome(nome)
                    if nome_normalizado in produtos_pagina_vistos:
                        continue
                    produtos_pagina_vistos.add(nome_normalizado)
                    
                    # Extrair preços
                    preco_normal = None
                    preco_desconto = None
                    tipo_desconto = None
                    
                    elemento_pai = produto_link.parent
                    if elemento_pai:
                        texto_completo = elemento_pai.get_text()
                        
                        # Procurar todos os preços
                        precos_encontrados = re.findall(r'R\$\s*[\d.,]+', texto_completo)
                        
                        if precos_encontrados:
                            # Se tem "à vista" ou "Pix", é desconto PIX
                            if re.search(r'à\s*vista|pix', texto_completo, re.IGNORECASE):
                                tipo_desconto = 'desconto_pix'
                                
                                # Se tem 2 preços: primeiro é normal, segundo é com desconto
                                if len(precos_encontrados) >= 2:
                                    preco_normal = self.extrair_preco(precos_encontrados[0])
                                    preco_desconto = self.extrair_preco(precos_encontrados[-1])
                                else:
                                    # Só tem o preço com desconto
                                    preco_desconto = self.extrair_preco(precos_encontrados[0])
                            
                            # Se tem % (percentual de desconto)
                            elif re.search(r'\d+%', texto_completo):
                                tipo_desconto = 'desconto'
                                
                                if len(precos_encontrados) >= 2:
                                    preco_normal = self.extrair_preco(precos_encontrados[0])
                                    preco_desconto = self.extrair_preco(precos_encontrados[-1])
                                else:
                                    preco_desconto = self.extrair_preco(precos_encontrados[0])
                            
                            # Sem desconto, só preço normal
                            else:
                                preco_normal = self.extrair_preco(precos_encontrados[0])
                    
                    # Extrair unidade de medida
                    unidade = self.extrair_unidade_medida(nome)
                    
                    produtos_pagina.append({
                        'nome': nome,
                        'categoria': categoria,
                        'subcategoria': subcategoria if subcategoria else 'NaN',
                        'unidade_medida': unidade,
                        'preco': preco_normal,
                        'preco_desconto': preco_desconto,
                        'tipo_desconto': tipo_desconto if tipo_desconto else 'NaN'
                    })
                    
                except Exception as e:
                    continue
            
        except Exception as e:
            print(f"⚠️  Erro ao acessar {url}: {e}")
        
        return produtos_pagina
    
    def processar_categoria(self, cat_info):
        """Processa uma categoria completa"""
        categoria = cat_info['categoria']
        subcategoria = cat_info['subcategoria']
        url_base = cat_info['url']
        
        print(f"🔄 {categoria} > {subcategoria or 'Geral'}")
        
        todos_produtos = []
        produtos_categoria_vistos = set()
        pagina = 1
        sem_produtos_count = 0
        
        while True:
            url = url_base if pagina == 1 else f"{url_base}?pg={pagina}"
            produtos = self.extrair_produtos_pagina(url, categoria, subcategoria)
            
            # Deduplica
            produtos_novos = []
            for produto in produtos:
                nome_norm = self.normalizar_nome(produto['nome'])
                if nome_norm not in produtos_categoria_vistos:
                    produtos_categoria_vistos.add(nome_norm)
                    produtos_novos.append(produto)
            
            if not produtos_novos:
                sem_produtos_count += 1
                if sem_produtos_count >= 2:
                    break
            else:
                sem_produtos_count = 0
                todos_produtos.extend(produtos_novos)
            
            pagina += 1
            time.sleep(0.3)
            
            if pagina > 20:
                break
        
        print(f"✅ {categoria} > {subcategoria or 'Geral'}: {len(todos_produtos)} produtos")
        return todos_produtos
    
    def executar(self):
        """Executa o scraping"""
        print("="*80)
        print(f" 🚀 SCRAPER - {self.fornecedor.upper()}")
        print("="*80)
        print(f" Iniciado: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        print(f" Workers: {self.max_workers}")
        print("="*80)
        print()
        
        inicio = time.time()
        categorias = self.get_categorias()
        
        print(f"📋 {len(categorias)} categorias/subcategorias")
        print()
        
        with ThreadPoolExecutor(max_workers=self.max_workers) as executor:
            futures = {executor.submit(self.processar_categoria, cat): cat 
                      for cat in categorias}
            
            for future in as_completed(futures):
                try:
                    produtos = future.result()
                    with self.lock:
                        for produto in produtos:
                            nome_norm = self.normalizar_nome(produto['nome'])
                            if nome_norm not in self.produtos_vistos:
                                self.produtos_vistos.add(nome_norm)
                                self.produtos.append(produto)
                except Exception as e:
                    print(f"❌ Erro: {e}")
        
        tempo_total = time.time() - inicio
        
        print()
        print("="*80)
        print(" ✅ SCRAPING CONCLUÍDO!")
        print("="*80)
        print(f" Tempo: {tempo_total:.2f}s ({tempo_total/60:.1f} min)")
        print(f" Produtos únicos: {len(self.produtos)}")
        if len(self.produtos) > 0:
            print(f" Velocidade: {len(self.produtos)/tempo_total:.2f} produtos/seg")
        print("="*80)
        print()
        
        return self.produtos
    
    def salvar_csv(self, nome_arquivo='produtos_fg7bebidas.csv'):
        """Salva os produtos em CSV"""
        if not self.produtos:
            print("⚠️  Nenhum produto para salvar!")
            return
        
        df = pd.DataFrame(self.produtos)
        
        # Ordenar colunas
        colunas = ['nome', 'categoria', 'subcategoria', 'unidade_medida', 
                   'preco', 'preco_desconto', 'tipo_desconto']
        df = df[colunas]
        
        # Remover duplicatas
        tamanho_antes = len(df)
        df = df.drop_duplicates(subset=['nome'], keep='first')
        tamanho_depois = len(df)
        
        if tamanho_antes != tamanho_depois:
            print(f"🔧 Removidas {tamanho_antes - tamanho_depois} duplicatas")
        
        df.to_csv(nome_arquivo, index=False, encoding='utf-8-sig')
        
        print(f"💾 Dados salvos em: {nome_arquivo}")
        print()
        print("📊 ESTATÍSTICAS:")
        print(f"   Total de produtos: {len(df)}")
        print(f"   Produtos com preço: {df['preco'].notna().sum()}")
        print(f"   Produtos com desconto: {df['preco_desconto'].notna().sum()}")
        print(f"   Descontos PIX: {(df['tipo_desconto'] == 'desconto_pix').sum()}")
        print(f"   Descontos normais: {(df['tipo_desconto'] == 'desconto').sum()}")
        print()
        print("📦 Produtos por categoria:")
        print(df['categoria'].value_counts())
        print()
        
        if df['preco'].notna().sum() > 0:
            print("💰 Análise de preços:")
            print(f"   Preço médio: R$ {df['preco'].mean():.2f}")
            print(f"   Preço mínimo: R$ {df['preco'].min():.2f}")
            print(f"   Preço máximo: R$ {df['preco'].max():.2f}")
            print()
        
        return df


def main():
    """Função principal"""
    scraper = FG7BebidasScraper(max_workers=None)
    scraper.executar()
    scraper.salvar_csv('produtos_fg7bebidas.csv')
    print("🎉 Concluído!")


if __name__ == "__main__":
    main()