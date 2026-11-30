#include <algorithm>
#include <cctype>
#include <cstdint>
#include <fstream>
#include <iostream>
#include <map>
#include <random>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

struct Token { std::string text; enum Kind { Id, Number, String, Symbol, End } kind; };
class Lexer {
  std::string s; size_t p=0;
  char peek(size_t n=0) const { return p+n<s.size()?s[p+n]:'\0'; }
  void ws(){ for(;;){ while(std::isspace((unsigned char)peek())) ++p; if(peek()=='-'&&peek(1)=='-'){while(peek()&&peek()!='\n')++p;}else break; } }
public:
  explicit Lexer(std::string x):s(std::move(x)){}
  Token next(){
    ws(); char c=peek(); if(!c)return {"",Token::End};
    if(std::isalpha((unsigned char)c)||c=='_'){size_t b=p++;while(std::isalnum((unsigned char)peek())||peek()=='_')++p;return{s.substr(b,p-b),Token::Id};}
    if(std::isdigit((unsigned char)c)){size_t b=p++;while(std::isalnum((unsigned char)peek())||peek()=='.')++p;return{s.substr(b,p-b),Token::Number};}
    if(c=='\''||c=='"'){char q=c;++p;std::string v;while(peek()&&peek()!=q){if(peek()=='\\'){++p;char e=peek();if(!e)break;switch(e){case'n':v+='\n';break;case'r':v+='\r';break;case't':v+='\t';break;default:v+=e;}++p;}else v+=s[p++];}if(peek()!=q)throw std::runtime_error("unterminated string");++p;return{v,Token::String};}
    for(auto op:{"..","==","~=","<=",">="})if(s.compare(p,2,op)==0){p+=2;return{op,Token::Symbol};}
    ++p;return{std::string(1,c),Token::Symbol};
  }
};
struct Ins { std::string op; int a=0; double n=0; bool numeric=false; };
class Compiler {
  Lexer lex; Token t; std::vector<Ins> code; std::vector<std::string> strings;
  std::map<std::string,int> locals; int nextLocal=1;
  void advance(){t=lex.next();}
  bool take(const std::string& x){if(t.text==x){advance();return true;}return false;}
  void need(const std::string& x){if(!take(x))throw std::runtime_error("expected '"+x+"' near '"+t.text+"'");}
  int str(const std::string& x){strings.push_back(x);return (int)strings.size();}
  void emit(std::string op,int a=0){code.push_back({std::move(op),a,0,false});}
  void emitNum(double n){code.push_back({"PUSHNUM",0,n,true});}
  int prec(const std::string& x){if(x=="or")return 1;if(x=="and")return 2;if(x=="=="||x=="~="||x=="<"||">"||"<="||">=")return 3;if(x=="..")return 4;if(x=="+"||x=="-")return 5;if(x=="*"||"/"||"%")return 6;if(x=="^")return 7;return 0;}
  std::string opname(const std::string& x){static std::map<std::string,std::string> m={{"+","ADD"},{"-","SUB"},{"*","MUL"},{"/","DIV"},{"%","MOD"},{"^","POW"},{"..","CONCAT"},{"==","EQ"},{"~=","NE"},{"<","LT"},{">","GT"},{"<=","LE"},{">=","GE"},{"and","AND"},{"or","OR"}};return m.at(x);}
  void args(){need("(");int n=0;if(!take(")")){do{expr(1);++n;}while(take(","));need(")");}emit("CALL",n);}
  void primary(){
    if(t.kind==Token::Number){double v=std::stod(t.text);advance();emitNum(v);}
    else if(t.kind==Token::String){int i=str(t.text);advance();emit("PUSHS",i);}
    else if(t.text=="true"||t.text=="false"||t.text=="nil"){std::string v=t.text;advance();emit(v=="true"?"TRUE":v=="false"?"FALSE":"NIL");}
    else if(t.text=="-"){advance();primary();emit("NEG");}
    else if(t.text=="not"){advance();primary();emit("NOT");}
    else if(take("(")){expr(1);need(")");}
    else if(t.kind==Token::Id){
      std::string name=t.text;advance();auto it=locals.find(name);if(it==locals.end())emit("GETGLOBAL",str(name));else emit("GETLOCAL",it->second);
    } else throw std::runtime_error("unsupported expression near '"+t.text+"'");
    for(;;){
      if(take(".")){if(t.kind!=Token::Id)throw std::runtime_error("expected property name");int k=str(t.text);advance();emit("PUSHS",k);emit("GETTABLE");}
      else if(take("[")){expr(1);need("]");emit("GETTABLE");}
      else if(t.text==":" ){advance();if(t.kind!=Token::Id)throw std::runtime_error("expected method name");int k=str(t.text);advance();emit("DUP");emit("PUSHS",k);emit("GETTABLE");need("(");int n=0;if(!take(")")){do{expr(1);++n;}while(take(","));need(")");}emit("CALLMETHOD",n);}
      else if(t.text=="(")args();
      else break;
    }
  }
  void expr(int minp){
    primary();
    while(true){int p=prec(t.text);if(p<minp)break;std::string op=t.text;advance();expr(p+(op=="^"||op==".."?0:1));emit(opname(op));}
  }
  void statement(){
    if(take("local")){
      if(t.kind!=Token::Id)throw std::runtime_error("expected local variable name");std::string name=t.text;advance();int slot=nextLocal++;locals[name]=slot;
      if(take("="))expr(1);else emit("NIL");emit("SETLOCAL",slot);return;
    }
    if(take("return")){if(t.kind==Token::End||t.text==";")emit("NIL");else expr(1);emit("RETURN");return;}
    if(t.kind==Token::Id){
      Token save=t;advance();
      if(take("=")){auto it=locals.find(save.text);if(it==locals.end())throw std::runtime_error("only local-variable assignment is supported");expr(1);emit("SETLOCAL",it->second);return;}
      // Rewind one token without changing lexer state is intentionally avoided:
      // expression statements are parsed from a fresh source slice in v1 via a call-only rule.
      if(t.text=="("){emit("GETGLOBAL",str(save.text));args();emit("POP");return;}
      throw std::runtime_error("only local assignments, calls, and return statements are supported");
    }
    if(t.text==";"){advance();return;}
    throw std::runtime_error("unsupported statement near '"+t.text+"'");
  }
public:
  explicit Compiler(const std::string& s):lex(s){advance();}
  void run(){while(t.kind!=Token::End){statement();take(";");}if(code.empty()||code.back().op!="RETURN"){emit("NIL");emit("RETURN");}}
  const std::vector<Ins>& instructions()const{return code;}
  const std::vector<std::string>& constants()const{return strings;}
};
static std::string quote(const std::string& s){std::ostringstream o;o<<'"';for(unsigned char c:s){if(c=='\\'||c=='"')o<<'\\'<<c;else if(c=='\n')o<<"\\n";else if(c=='\r')o<<"\\r";else if(c=='\t')o<<"\\t";else if(c<32||c>126)o<<"\\"<<(int)c;else o<<c;}o<<'"';return o.str();}
int main(int argc,char**argv){
  std::string in,out,seed;for(int i=1;i<argc;i++){std::string a=argv[i];if(a=="--input"&&i+1<argc)in=argv[++i];else if(a=="--output"&&i+1<argc)out=argv[++i];else if(a=="--seed"&&i+1<argc)seed=argv[++i];}
  if(in.empty()||out.empty()||seed.empty()){std::cerr<<"usage: release-luau --input FILE --output FILE --seed HEX\n";return 2;}
  try{
    std::ifstream f(in);if(!f)throw std::runtime_error("cannot read input");std::string src((std::istreambuf_iterator<char>(f)),{});
    Compiler c(src);c.run();std::seed_seq seq(seed.begin(),seed.end());std::mt19937 rng(seq);std::vector<int> ids(21);for(int i=0;i<21;i++)ids[i]=i+11;std::shuffle(ids.begin(),ids.end(),rng);int key=(int)(rng()%239)+1;
    std::map<std::string,int> op;std::vector<std::string> names={"PUSHS","PUSHNUM","TRUE","FALSE","NIL","GETGLOBAL","GETLOCAL","SETLOCAL","GETTABLE","DUP","CALL","CALLMETHOD","ADD","SUB","MUL","DIV","MOD","POW","CONCAT","POP","RETURN"};for(size_t i=0;i<names.size();i++)op[names[i]]=ids[i];
    std::ofstream o(out);if(!o)throw std::runtime_error("cannot write output");
    o<<"-- ReleaseLuau VM v1 | randomized build\nlocal _K="<<key<<";local _C={";
    for(size_t i=0;i<c.constants().size();i++){if(i)o<<",";o<<"{";for(size_t j=0;j<c.constants()[i].size();j++){if(j)o<<",";o<<(((unsigned char)c.constants()[i][j])^key);}o<<"}";}
    o<<"};local _S={} for i,v in ipairs(_C) do local b={} for j=1,#v do b[j]=string.char(bit32.bxor(v[j],_K)) end _S[i]=table.concat(b) end\n";
    o<<"local _I={";const auto& ins=c.instructions();for(size_t i=0;i<ins.size();i++){if(i)o<<",";o<<"{"<<op[ins[i].op];if(ins[i].op=="PUSHNUM")o<<","<<ins[i].n;else if(ins[i].a)o<<","<<((ins[i].op=="PUSHS"||ins[i].op=="GETGLOBAL")?ins[i].a:ins[i].a);o<<"}";}o<<"}\n";
    o<<"local _L,_V={},{};local _P=0;local _E=(getfenv and getfenv()) or _G;local _U=table.unpack or unpack;local _pc=1;while true do local q=_I[_pc];if not q then break end;_pc=_pc+1;local x=q[1];";
    auto branch=[&](const std::string& n,const std::string& body){o<<"if x=="<<op[n]<<" then "<<body;};
    branch("PUSHS","_P=_P+1;_V[_P]=_S[q[2]];");
    o<<"elseif x=="<<op["PUSHNUM"]<<" then _P=_P+1;_V[_P]=q[2];";
    o<<"elseif x=="<<op["TRUE"]<<" then _P=_P+1;_V[_P]=true;";
    o<<"elseif x=="<<op["FALSE"]<<" then _P=_P+1;_V[_P]=false;";
    o<<"elseif x=="<<op["NIL"]<<" then _P=_P+1;_V[_P]=nil;";
    o<<"elseif x=="<<op["GETGLOBAL"]<<" then _P=_P+1;_V[_P]=_E[_S[q[2]]];";
    o<<"elseif x=="<<op["GETLOCAL"]<<" then _P=_P+1;_V[_P]=_L[q[2]];";
    o<<"elseif x=="<<op["SETLOCAL"]<<" then _L[q[2]]=_V[_P];_V[_P]=nil;_P=_P-1;";
    o<<"elseif x=="<<op["GETTABLE"]<<" then local k=_V[_P];_P=_P-1;_V[_P]=_V[_P][k];";
    o<<"elseif x=="<<op["DUP"]<<" then _P=_P+1;_V[_P]=_V[_P-1];";
    o<<"elseif x=="<<op["CALL"]<<" then local a={} for j=q[2],1,-1 do a[j]=_V[_P];_P=_P-1 end;local fn=_V[_P];_P=_P-1;local r=fn(_U(a,1,q[2]));_P=_P+1;_V[_P]=r;";
    o<<"elseif x=="<<op["CALLMETHOD"]<<" then local a={} for j=q[2],1,-1 do a[j]=_V[_P];_P=_P-1 end;local fn=_V[_P];local self=_V[_P-1];_P=_P-1;local r=fn(self,_U(a,1,q[2]));_V[_P]=r;";
    const std::vector<std::pair<std::string,std::string>> bin={{"ADD","+"},{"SUB","-"},{"MUL","*"},{"DIV","/"},{"MOD","%"},{"POW","^"},{"CONCAT",".."},{"EQ","=="},{"NE","~="},{"LT","<"},{"GT",">"},{"LE","<="},{"GE",">="},{"AND","and"},{"OR","or"}};
    for(auto &b:bin)o<<"elseif x=="<<op[b.first]<<" then local b=_V[_P];_P=_P-1;local a=_V[_P];_V[_P]=a "<<b.second<<" b;";
    o<<"elseif x=="<<op["NEG"]<<" then _V[_P]=-_V[_P];elseif x=="<<op["NOT"]<<" then _V[_P]=not _V[_P];";
    o<<"elseif x=="<<op["POP"]<<" then _V[_P]=nil;_P=_P-1;elseif x=="<<op["RETURN"]<<" then return _V[_P];else error('invalid VM opcode') end end\n";
    o.close();if(!o)throw std::runtime_error("failed writing VM output");
  }catch(const std::exception&e){std::cerr<<e.what()<<"\n";return 1;}return 0;
}
