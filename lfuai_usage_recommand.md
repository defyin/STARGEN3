Academic Graph API
学术图谱核心数据接口 - /graph/v1
论文数据接口
GET
/graph/v1/paper/search
论文相关性搜索，支持复杂查询条件和字段过滤

参数: query (必需), fields, limit, offset, year, venue, fieldsOfStudy, minCitationCount, publicationTypes, openAccessPdf
GET
/graph/v1/paper/search/bulk
大规模论文数据检索，支持布尔逻辑查询和排序

参数: query, fields, sort, token, 支持所有过滤条件
GET
/graph/v1/paper/search/match
基于标题的精确匹配搜索，返回最佳匹配结果

参数: query (必需), fields, 支持过滤条件
GET
/graph/v1/paper/{paperId}
获取指定论文的完整详细信息

支持ID类型: SHA, CorpusId, DOI, ARXIV, MAG, ACL, PMID, PMCID, URL
POST
/graph/v1/paper/batch
一次性获取多篇论文的详细信息（最多500篇）

请求体: {"ids": ["paperId1", "paperId2", ...]}, 查询参数: fields
GET
/graph/v1/paper/{paperId}/citations
获取引用该论文的其他论文列表

参数: fields, limit, offset
GET
/graph/v1/paper/{paperId}/references
获取该论文引用的参考文献列表

参数: fields, limit, offset
GET
/graph/v1/paper/{paperId}/authors
获取论文的作者详细信息

参数: fields, limit, offset
GET
/graph/v1/paper/autocomplete
论文查询自动完成建议（适用于搜索框）

参数: query (必需，最多100字符)
作者数据接口
GET
/graph/v1/author/search
按姓名搜索学术作者

参数: query (必需), fields, limit, offset
GET
/graph/v1/author/{authorId}
获取指定作者的详细信息

参数: fields
POST
/graph/v1/author/batch
一次性获取多个作者的信息（最多1000个）

请求体: {"ids": ["authorId1", "authorId2", ...]}, 查询参数: fields
GET
/graph/v1/author/{authorId}/papers
获取作者发表的论文列表

参数: fields, limit, offset
文本片段搜索
GET
/graph/v1/snippet/search
在论文全文中搜索文本片段（约500词的摘录）

参数: query (必需), fields, limit, paperIds, 支持过滤条件
Recommendations API
智能论文推荐系统 - /recommendations/v1
GET
/recommendations/v1/papers/forpaper/{paperId}
基于单篇论文获取相关推荐论文

参数: fields, limit (最多500), from (recent/all-cs)
POST
/recommendations/v1/papers/
基于正负样本论文列表获取个性化推荐

请求体: {"positivePaperIds": [...], "negativePaperIds": [...]}, 参数: fields, limit
Datasets API
批量数据下载接口 - /datasets/v1
GET
/datasets/v1/release/
获取所有可用的数据集版本列表

返回: 版本ID数组（如 ["2023-08-01", "2023-08-08", ...]）
GET
/datasets/v1/release/{releaseId}
获取特定版本的数据集列表和元数据

releaseId: 版本ID或 "latest" 获取最新版本
GET
/datasets/v1/release/{releaseId}/dataset/{datasetName}
获取特定数据集的下载链接

常用数据集: papers, authors, citations, abstracts, embeddings, tldrs
GET
/datasets/v1/diffs/{startId}/to/{endId}/{datasetName}
获取两个版本之间的增量更新数据

用途: 高效更新现有数据集，避免重新下载所有数据
完整代码示例
实际项目中的使用示例 - JavaScript, Python, cURL
JavaScript / Node.js
前端 & 后端
高级论文搜索
复制代码
// JavaScript 示例 - 论文搜索
const apiKey = 'your-api-key';
const query = 'machine learning';

fetch(`https://lifuai.com/api/v1/graph/v1/paper/search?query=${encodeURIComponent(query)}&limit=10&fields=title,authors,year,abstract,citationCount`, {
  method: 'GET',
  headers: {
    'Authorization': `Bearer ${apiKey}`,
    'Content-Type': 'application/json'
  }
})
.then(response => response.json())
.then(data => {
  console.log('搜索结果:', data);
  data.data.forEach(paper => {
    console.log(`标题: ${paper.title}`);
    console.log(`作者: ${paper.authors?.map(a => a.name).join(', ')}`);
    console.log(`年份: ${paper.year}`);
    console.log(`引用数: ${paper.citationCount}`);
    console.log('---');
  });
})
.catch(error => console.error('请求失败:', error));
作者搜索与分析
复制代码
// JavaScript 示例 - 作者搜索
const authorQuery = 'Geoffrey Hinton';

fetch(`https://lifuai.com/api/v1/graph/v1/author/search?query=${encodeURIComponent(authorQuery)}&fields=name,affiliations,paperCount,citationCount,hIndex`, {
  method: 'GET',
  headers: {
    'Authorization': `Bearer ${apiKey}`,
    'Content-Type': 'application/json'
  }
})
.then(response => response.json())
.then(data => {
  console.log('作者搜索结果:', data);
  data.data.forEach(author => {
    console.log(`姓名: ${author.name}`);
    console.log(`机构: ${author.affiliations?.join(', ')}`);
    console.log(`论文数: ${author.paperCount}`);
    console.log(`引用数: ${author.citationCount}`);
    console.log(`H指数: ${author.hIndex}`);
    console.log('---');
  });
})
.catch(error => console.error('请求失败:', error));
智能论文推荐
复制代码
// JavaScript 示例 - 论文推荐
const paperId = '649def34f8be52c8b66281af98ae884c09aef38b';

fetch(`https://lifuai.com/api/v1/recommendations/v1/papers/forpaper/${paperId}?fields=title,authors,year,abstract&limit=5`, {
  method: 'GET',
  headers: {
    'Authorization': `Bearer ${apiKey}`,
    'Content-Type': 'application/json'
  }
})
.then(response => response.json())
.then(data => {
  console.log('推荐论文:', data);
  data.recommendedPapers.forEach(paper => {
    console.log(`标题: ${paper.title}`);
    console.log(`作者: ${paper.authors?.map(a => a.name).join(', ')}`);
    console.log(`年份: ${paper.year}`);
    console.log('---');
  });
})
.catch(error => console.error('请求失败:', error));
Python
数据分析 & 研究
智能论文搜索
复制代码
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
api_key = "your-api-key"
search_papers("transformer neural network", limit=5)
大规模数据检索
复制代码
# Python 示例 - 批量论文搜索
import requests
import json

def bulk_search_papers(query, fields=None, filters=None):
    url = "https://lifuai.com/api/v1/graph/v1/paper/search/bulk"
    params = {
        'query': query,
        'fields': fields or 'title,authors,year,citationCount',
        'sort': 'citationCount:desc'
    }
    
    # 添加过滤条件
    if filters:
        params.update(filters)
    
    headers = {
        'Authorization': f'Bearer {api_key}',
        'Content-Type': 'application/json'
    }
    
    all_papers = []
    
    try:
        while True:
            response = requests.get(url, params=params, headers=headers)
            response.raise_for_status()
            
            data = response.json()
            all_papers.extend(data['data'])
            
            # 检查是否有更多结果
            if 'token' not in data:
                break
                
            params['token'] = data['token']
            print(f"已获取 {len(all_papers)} 篇论文...")
        
        print(f"总共获取 {len(all_papers)} 篇论文")
        return all_papers
        
    except requests.exceptions.RequestException as e:
        print(f"请求失败: {e}")
        return []

# 使用示例 - 搜索2020年后高引用的机器学习论文
filters = {
    'year': '2020-',
    'minCitationCount': '100',
    'fieldsOfStudy': 'Computer Science',
    'openAccessPdf': ''  # 只要开放获取的论文
}

papers = bulk_search_papers(
    "machine learning", 
    fields="title,authors,year,citationCount,venue,openAccessPdf",
    filters=filters
)
作者深度分析
复制代码
# Python 示例 - 作者分析
import requests
import json

def analyze_author(author_id):
    # 获取作者基本信息
    url = f"https://lifuai.com/api/v1/graph/v1/author/{author_id}"
    params = {
        'fields': 'name,affiliations,homepage,paperCount,citationCount,hIndex'
    }
    
    headers = {
        'Authorization': f'Bearer {api_key}',
        'Content-Type': 'application/json'
    }
    
    try:
        response = requests.get(url, params=params, headers=headers)
        response.raise_for_status()
        author = response.json()
        
        print(f"作者分析: {author['name']}")
        print(f"机构: {', '.join(author.get('affiliations', []))}")
        print(f"主页: {author.get('homepage', 'N/A')}")
        print(f"论文数量: {author.get('paperCount', 0)}")
        print(f"总引用数: {author.get('citationCount', 0)}")
        print(f"H指数: {author.get('hIndex', 0)}")
        print("\n" + "="*50 + "\n")
        
        # 获取作者最新论文
        papers_url = f"https://lifuai.com/api/v1/graph/v1/author/{author_id}/papers"
        papers_params = {
            'fields': 'title,year,citationCount,venue',
            'limit': 10
        }
        
        papers_response = requests.get(papers_url, params=papers_params, headers=headers)
        papers_response.raise_for_status()
        papers_data = papers_response.json()
        
        print("最新论文:")
        for paper in papers_data['data']:
            print(f"- {paper.get('title', 'N/A')} ({paper.get('year', 'N/A')})")
            print(f"  期刊/会议: {paper.get('venue', 'N/A')}")
            print(f"  引用数: {paper.get('citationCount', 0)}")
            print()
        
    except requests.exceptions.RequestException as e:
        print(f"请求失败: {e}")

# 使用示例
analyze_author('1741101')  # Oren Etzioni
批量数据集操作
复制代码
# Python 示例 - 数据集下载
import requests
import json

def list_available_datasets():
    """获取可用的数据集版本"""
    url = "https://lifuai.com/api/v1/datasets/v1/release/"
    headers = {'Authorization': f'Bearer {api_key}'}
    
    response = requests.get(url, headers=headers)
    response.raise_for_status()
    
    releases = response.json()
    print(f"可用版本: {releases[-5:]}")  # 显示最新5个版本
    return releases

def get_dataset_info(release_id='latest', dataset_name='papers'):
    """获取特定数据集的下载信息"""
    url = f"https://lifuai.com/api/v1/datasets/v1/release/{release_id}/dataset/{dataset_name}"
    headers = {'Authorization': f'Bearer {api_key}'}
    
    response = requests.get(url, headers=headers)
    response.raise_for_status()
    
    dataset = response.json()
    print(f"数据集: {dataset['name']}")
    print(f"描述: {dataset['description']}")
    print(f"文件数量: {len(dataset['files'])}")
    
    return dataset

# 使用示例
releases = list_available_datasets()
dataset_info = get_dataset_info('latest', 'papers')
cURL
命令行 & 测试
💡 快速测试提示
• 将示例中的 your-api-key 替换为您的真实API密钥

• 在命令行中运行这些命令可以快速测试API功能

• 添加 | jq 可以美化JSON输出

• 使用 -w "%{http_code}" 查看HTTP状态码

⚡ 快速验证命令：

curl -H "Authorization: Bearer your-api-key" "https://lifuai.com/api/v1/graph/v1/paper/search?query=AI&limit=1" | jq
论文搜索与过滤
复制代码
# cURL 示例 - 论文搜索
curl -X GET "https://lifuai.com/api/v1/graph/v1/paper/search" \
  -H "Authorization: Bearer your-api-key" \
  -H "Content-Type: application/json" \
  -G \
  -d "query=machine learning" \
  -d "limit=10" \
  -d "fields=title,authors,year,abstract,citationCount,venue"

# 带过滤条件的搜索
curl -X GET "https://lifuai.com/api/v1/graph/v1/paper/search" \
  -H "Authorization: Bearer your-api-key" \
  -G \
  -d "query=transformer neural network" \
  -d "year=2020-2023" \
  -d "fieldsOfStudy=Computer Science" \
  -d "minCitationCount=100" \
  -d "openAccessPdf=" \
  -d "fields=title,authors,year,citationCount,venue,openAccessPdf"
获取论文详情
复制代码
# cURL 示例 - 获取论文详情
curl -X GET "https://lifuai.com/api/v1/graph/v1/paper/649def34f8be52c8b66281af98ae884c09aef38b" \
  -H "Authorization: Bearer your-api-key" \
  -H "Content-Type: application/json" \
  -G \
  -d "fields=title,authors,year,abstract,citationCount,referenceCount,venue,openAccessPdf,fieldsOfStudy"

# 使用DOI获取论文
curl -X GET "https://lifuai.com/api/v1/graph/v1/paper/DOI:10.18653/v1/N18-3011" \
  -H "Authorization: Bearer your-api-key" \
  -G \
  -d "fields=title,abstract,citationCount"
批量获取论文
复制代码
# cURL 示例 - 批量获取论文
curl -X POST "https://lifuai.com/api/v1/graph/v1/paper/batch" \
  -H "Authorization: Bearer your-api-key" \
  -H "Content-Type: application/json" \
  -G \
  -d "fields=title,authors,year,citationCount" \
  -d '{
    "ids": [
      "649def34f8be52c8b66281af98ae884c09aef38b",
      "ARXIV:2106.15928", 
      "DOI:10.18653/v1/N18-3011"
    ]
  }'
作者搜索
复制代码
# cURL 示例 - 作者搜索
curl -X GET "https://lifuai.com/api/v1/graph/v1/author/search" \
  -H "Authorization: Bearer your-api-key" \
  -H "Content-Type: application/json" \
  -G \
  -d "query=Geoffrey Hinton" \
  -d "fields=name,affiliations,paperCount,citationCount,hIndex,homepage"

# 获取作者论文列表
curl -X GET "https://lifuai.com/api/v1/graph/v1/author/1741101/papers" \
  -H "Authorization: Bearer your-api-key" \
  -G \
  -d "fields=title,year,citationCount,venue" \
  -d "limit=20"
智能推荐
复制代码
# cURL 示例 - 论文推荐
curl -X GET "https://lifuai.com/api/v1/recommendations/v1/papers/forpaper/649def34f8be52c8b66281af98ae884c09aef38b" \
  -H "Authorization: Bearer your-api-key" \
  -H "Content-Type: application/json" \
  -G \
  -d "fields=title,authors,year,abstract,citationCount" \
  -d "limit=10"

# 基于多篇论文的推荐
curl -X POST "https://lifuai.com/api/v1/recommendations/v1/papers/" \
  -H "Authorization: Bearer your-api-key" \
  -H "Content-Type: application/json" \
  -G \
  -d "fields=title,authors,year" \
  -d "limit=5" \
  -d '{
    "positivePaperIds": [
      "649def34f8be52c8b66281af98ae884c09aef38b",
      "ARXIV:2106.15928"
    ],
    "negativePaperIds": [
      "some-paper-id-to-avoid"
    ]
  }'
引用与参考文献
复制代码
# cURL 示例 - 引用和参考文献
# 获取引用该论文的其他论文
curl -X GET "https://lifuai.com/api/v1/graph/v1/paper/649def34f8be52c8b66281af98ae884c09aef38b/citations" \
  -H "Authorization: Bearer your-api-key" \
  -G \
  -d "fields=contexts,isInfluential,title,authors,year" \
  -d "limit=50"

# 获取该论文的参考文献
curl -X GET "https://lifuai.com/api/v1/graph/v1/paper/649def34f8be52c8b66281af98ae884c09aef38b/references" \
  -H "Authorization: Bearer your-api-key" \
  -G \
  -d "fields=contexts,title,authors,year,citationCount" \
  -d "limit=50"
高级特性与最佳实践
提升API使用效率的技巧和注意事项
📋 智能字段选择
使用 fields 参数只获取需要的数据，显著提升性能：

// 基础字段
?fields=title,authors,year,citationCount

// 嵌套字段
?fields=title,authors.name,authors.affiliations,citations.title

// 特殊字段
?fields=title,embedding.specter_v2,openAccessPdf
🔍 搜索查询优化
标准搜索 (/paper/search):
• 最多1000条结果，按相关性排序
• 适合用户查询和展示
批量搜索 (/paper/search/bulk):
• 支持布尔逻辑：+（AND）、|（OR）、-（NOT）
• 最多1000万条结果，可排序
• 适合数据分析和挖掘
🎯 精确过滤
// 时间范围
?year=2020-2023
?publicationDateOrYear=2020-01:2023-12

// 学科领域
?fieldsOfStudy=Computer Science,Physics

// 期刊/会议
?venue=Nature,Science

// 引用数量
?minCitationCount=100

// 开放获取
?openAccessPdf=

// 发表类型
?publicationTypes=JournalArticle,Conference
⚡ 批量操作优化
批量获取限制：

• 论文批量：最多500个ID
• 作者批量：最多1000个ID
• 单次响应：最多10MB数据
分页策略：

• 使用 offset/limit 进行分页
• 批量搜索使用 token 进行连续获取
响应格式与错误处理
了解API响应结构和常见错误处理
✅ 成功响应 (200)
{
  "data": [...],           // 返回的数据数组
  "total": 1234,          // 总数量（搜索结果）
  "offset": 0,            // 当前偏移量
  "next": 10,             // 下一页偏移量
  "token": "xyz..."       // 继续获取的令牌（批量搜索）
}
❌ 错误响应 (4xx/5xx)
{
  "error": "insufficient_credits",
  "message": "API调用额度不足，请充值",
  "current_credits": 0,
  "required_credits": 1
}
📋 响应头信息
X-Credits-Remaining: 剩余额度数量
X-Credits-Consumed: 本次消耗额度
X-Response-Time: 响应时间(毫秒)
X-Request-ID: 请求唯一标识符
⚠️ 常见错误码
401
API密钥无效或已过期
403
积分不足或权限不够
404
论文、作者或资源未找到
400
请求参数错误或格式不正确
429
请求频率超限
500
服务器内部错误