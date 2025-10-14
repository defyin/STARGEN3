# Python 示例 - 论文搜索
import requests
import json

def search_papers(query, limit=10):
    url = "https://lifuai.com/api/v1/graph/v1/paper/search"
    params = {
        'query': query,
        'limit': limit,
        'fields': 'title,authors,year,abstract,citationCount,venue,openAccessPdf'
    }
    
    headers = {
        'Authorization': f'Bearer {api_key}',
        'Content-Type': 'application/json'
    }
    
    try:
        response = requests.get(url, params=params, headers=headers)
        response.raise_for_status()
        
        data = response.json()
        print(f"找到 {data['total']} 篇相关论文:")
        
        for paper in data['data']:
            print(f"标题: {paper.get('title', 'N/A')}")
            print(f"作者: {', '.join([a['name'] for a in paper.get('authors', [])])}")
            print(f"年份: {paper.get('year', 'N/A')}")
            print(f"期刊/会议: {paper.get('venue', 'N/A')}")
            print(f"引用数: {paper.get('citationCount', 0)}")
            print(f"开放获取: {'是' if paper.get('openAccessPdf') else '否'}")
            print("---")
            
    except requests.exceptions.RequestException as e:
        print(f"请求失败: {e}")

# 使用示例
api_key = "sk-user-7AE72F1315B08F8D336449881E353379"
search_papers("transformer neural network", limit=5)