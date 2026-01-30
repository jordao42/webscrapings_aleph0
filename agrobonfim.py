"""
Scraper PARALELO - Agrobonfim (V3 - PADRONIZADA)
Mesma estrutura do FG7: preco, preco_desconto, tipo_desconto
"""

import requests
from bs4 import BeautifulSoup
import pandas as pd
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from threading import Lock
from datetime import datetime
import os


class AgrobonfimScraper:
    """Scraper paralelo para Agrobonfim"""
    
    def __init__(self, max_workers=None):
        """Inicializa o scraper"""
        self.base_url = "https://agrobonfim.com.br"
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
        self.lock = Lock()
        self.fornecedor = 'agrobonfim'
    
    def extrair_unidade_medida(self, nome_produto):
        """Extrai unidade de medida do nome"""
        match = re.search(r'\(([^)]+)\)(?:\s*$)', nome_produto)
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
        nome = nome_bruto
        
        # Remove preços
        nome = re.sub(r'R\$\s*[\d.,]+', '', nome)
        
        # Remove botões/ações
        nome = re.sub(r'Comprar', '', nome, flags=re.IGNORECASE)
        nome = re.sub(r'Ver produto', '', nome, flags=re.IGNORECASE)
        
        # Remove espaços extras
        nome = ' '.join(nome.split())
        
        return nome.strip()
    
    def get_categorias(self):
        """Retorna todas as categorias"""
        estrutura = {
            'Hortifrúti': [
                'Verduras',
                'Frutas',
                'Legumes',
                'Ervas & Temperos Frescos',
                'Pimentas',
                'Ovos',
                'Cogumelos',
                'Brotos e Flores Comestíveis',
                'Minis',
                'Orgânicos'
            ],
            'Empório': [
                'Conservas & Enlatados',
                'Grãos & Cereais',
                'Doces & Laticínios'
            ],
            'Congelados': [
                'Polpas',
                'Frutas',
                'Vegetais',
                'Batatas',
                'Salgados',
                'Açaí',
                'Hamburgueres'
            ],
            'Orientais': [],
            'Exóticos': [],
            'Amazônia': []
        }
        
        urls_categorias = {
            'Hortifrúti': 'hortifruti',
            'Empório': 'emporio',
            'Congelados': 'congelados',
            'Orientais': 'produtos-orientais',
            'Exóticos': 'exoticos',
            'Amazônia': 'amazonia'
        }
        
        mapeamento_urls = {
            'verduras': 'verduras',
            'frutas': 'frutas',
            'legumes': 'legumes',
            'ervas & temperos frescos': 'ervas-temperos',
            'pimentas': 'pimentas',
            'ovos': 'ovos',
            'cogumelos': 'cogumelos',
            'brotos e flores comestíveis': 'brotos-e-flores-comestiveis',
            'minis': 'minis',
            'orgânicos': 'organicos',
            'conservas & enlatados': 'conservas-enlatados',
            'grãos & cereais': 'graos-cereais',
            'doces & laticínios': 'doces-laticinios',
            'polpas': 'polpas-congeladas',
            'vegetais': 'vegetais-congelados',
            'batatas': 'batatas-congeladas',
            'salgados': 'salgados-congelados',
            'açaí': 'acai-congelados',
            'hamburgueres': 'hamburgueres-congelados'
        }
        
        categorias = []
        for categoria, subcategorias in estrutura.items():
            if not subcategorias:
                categorias.append({
                    'categoria': categoria,
                    'subcategoria': None,
                    'url': f"{self.base_url}/{urls_categorias[categoria]}/"
                })
            else:
                for subcategoria in subcategorias:
                    if categoria == 'Congelados' and subcategoria == 'Frutas':
                        sub_url = 'frutas-congeladas'
                    else:
                        sub_url = mapeamento_urls.get(subcategoria.lower(), 
                                                      subcategoria.lower().replace(' ', '-'))
                    
                    categorias.append({
                        'categoria': categoria,
                        'subcategoria': subcategoria,
                        'url': f"{self.base_url}/{urls_categorias[categoria]}/{sub_url}/"
                    })
        
        return categorias
    
    def extrair_produtos_pagina(self, url, categoria, subcategoria):
        """Extrai produtos de uma página"""
        produtos_pagina = []
        
        try:
            response = requests.get(url, headers=self.headers, timeout=10)
            response.raise_for_status()
            soup = BeautifulSoup(response.content, 'html.parser')
            
            # Encontrar todos os produtos
            produtos_html = soup.find_all('a', href=lambda x: x and '/produtos/' in x)
            
            for produto in produtos_html:
                try:
                    # Extrair nome
                    nome_tag = produto.find('h2') or produto.find('h3')
                    if not nome_tag:
                        continue
                    
                    nome_bruto = nome_tag.get_text(strip=True)
                    nome = self.limpar_nome_produto(nome_bruto)
                    
                    # Extrair preços
                    preco_normal = None
                    preco_desconto = None
                    tipo_desconto = None
                    
                    # Procurar por preços no elemento
                    texto_completo = produto.get_text()
                    precos_encontrados = re.findall(r'R\$[\d.,]+', texto_completo)
                    
                    if precos_encontrados:
                        # Agrobonfim geralmente só tem um preço
                        # Se tiver mais de um, o último costuma ser o atual
                        if len(precos_encontrados) >= 2:
                            # Tem desconto
                            preco_normal = self.extrair_preco(precos_encontrados[0])
                            preco_desconto = self.extrair_preco(precos_encontrados[-1])
                            
                            # Verificar se é desconto PIX
                            if re.search(r'pix', texto_completo, re.IGNORECASE):
                                tipo_desconto = 'desconto_pix'
                            else:
                                tipo_desconto = 'desconto'
                        else:
                            # Só um preço = preço normal
                            preco_normal = self.extrair_preco(precos_encontrados[0])
                    
                    # Extrair unidade de medida
                    unidade = self.extrair_unidade_medida(nome)
                    
                    produtos_pagina.append({
                        'nome': nome,
                        'categoria': categoria,
                        'subcategoria': subcategoria if subcategoria else 'NaN',
                        'unidade_medida': unidade,
                        'preco': preco_normal,
                        'preco_desconto': preco_desconto if preco_desconto else None,
                        'tipo_desconto': tipo_desconto if tipo_desconto else 'NaN'
                    })
                    
                except:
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
        pagina = 1
        
        while True:
            url = url_base if pagina == 1 else f"{url_base}page/{pagina}/"
            produtos = self.extrair_produtos_pagina(url, categoria, subcategoria)
            
            if not produtos:
                break
            
            todos_produtos.extend(produtos)
            pagina += 1
            time.sleep(0.3)
        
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
                        self.produtos.extend(produtos)
                except Exception as e:
                    print(f"❌ Erro: {e}")
        
        tempo_total = time.time() - inicio
        
        print()
        print("="*80)
        print(" ✅ SCRAPING CONCLUÍDO!")
        print("="*80)
        print(f" Tempo: {tempo_total:.2f}s ({tempo_total/60:.1f} min)")
        print(f" Produtos: {len(self.produtos)}")
        if len(self.produtos) > 0:
            print(f" Velocidade: {len(self.produtos)/tempo_total:.2f} produtos/seg")
        print("="*80)
        print()
        
        return self.produtos
    
    def salvar_csv(self, nome_arquivo='produtos_agrobonfim.csv'):
        """Salva os produtos em CSV"""
        if not self.produtos:
            print("⚠️  Nenhum produto para salvar!")
            return
        
        df = pd.DataFrame(self.produtos)
        
        # Ordenar colunas - MESMA ESTRUTURA DO FG7
        colunas = ['nome', 'categoria', 'subcategoria', 'unidade_medida', 
                   'preco', 'preco_desconto', 'tipo_desconto']
        df = df[colunas]
        
        # Preencher NaN onde não houver desconto
        df['preco_desconto'] = df['preco_desconto'].fillna('NaN')
        df['tipo_desconto'] = df['tipo_desconto'].fillna('NaN')
        
        df.to_csv(nome_arquivo, index=False, encoding='utf-8-sig')
        
        print(f"💾 Dados salvos em: {nome_arquivo}")
        print()
        print("📊 ESTATÍSTICAS:")
        print(f"   Total de produtos: {len(df)}")
        print(f"   Produtos com preço: {df['preco'].notna().sum()}")
        
        # Contar descontos (excluindo 'NaN' string)
        produtos_com_desconto = df[df['preco_desconto'] != 'NaN']['preco_desconto'].notna().sum()
        print(f"   Produtos com desconto: {produtos_com_desconto}")
        
        if produtos_com_desconto > 0:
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
    scraper = AgrobonfimScraper(max_workers=None)
    scraper.executar()
    scraper.salvar_csv('produtos_agrobonfim.csv')
    print("🎉 Concluído!")


if __name__ == "__main__":
    main()