"""
Accuracy corpus: buggy programs must be reported (on the right line) and
correct programs must not be.

Run with:
    python -m pytest tests/test_accuracy.py
"""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from analyzers import (c_analyzer, java_analyzer, javascript_analyzer,  # noqa: E402
                       python_analyzer)
from backend.validation_pipeline import validate_pipeline  # noqa: E402

ANALYZERS = {"Python": python_analyzer, "Java": java_analyzer,
             "C": c_analyzer, "JavaScript": javascript_analyzer}
EXT = {"Python": ".py", "Java": ".java", "C": ".c", "JavaScript": ".js"}


def java(body, extra=""):
    return ("public class Main {\n" + extra +
            "  public static void main(String[] args) {\n" + body + "  }\n}\n")


def c(body, extra=""):
    return "#include <stdio.h>\n#include <stdlib.h>\n" + extra + "int main(void) {\n" + body + "    return 0;\n}\n"


# (language, name, code, expected bug line or None for a correct program)
CASES = [
    # ── Python: defects ──
    ("Python", "div literal arg", "def divide(a, b):\n    return a / b\n\nprint(divide(10, 0))\n", 2),
    ("Python", "div variable arg", "def divide(a,b):\n    return a/b\nx=10\ny=0\nr=divide(x,y)\nprint(r)\n", 2),
    ("Python", "div through two calls", "def f(a, b):\n    return a / b\ndef g(x):\n    return f(1, x)\nprint(g(0))\n", 4),
    ("Python", "div default arg", "def f(a, b=0):\n    return a / b\nprint(f(3))\n", 2),
    ("Python", "div variable", "a=10\nb=0\nprint(a/b)\n", 3),
    ("Python", "div computed zero", "a=5\nb=a-5\nprint(a%b)\n", 3),
    ("Python", "augmented div", "a=5\nb=0\na/=b\nprint(a)\n", 3),
    ("Python", "div one path", "import sys\nb=0\nif len(sys.argv)>1:\n    b=2\nprint(1/b)\n", 5),
    ("Python", "average of empty", "def avg(s):\n    return sum(s)/len(s)\nprint(avg([]))\n", 2),
    ("Python", "index", "nums=[1,2,3]\nprint(nums[5])\n", 2),
    ("Python", "negative index", "nums=[1,2]\nprint(nums[-3])\n", 2),
    ("Python", "off by one", "n=[1,2]\nfor i in range(len(n)+1):\n    print(n[i])\n", 3),
    ("Python", "off by one next", "n=[1,2]\nfor i in range(len(n)):\n    print(n[i]+n[i+1])\n", 3),
    ("Python", "empty dict", "d={}\nprint(d['k'])\n", 2),
    ("Python", "str + int", "age=20\nprint('Age: '+age)\n", 2),
    ("Python", "input compare", "age=input('age')\nif age>18:\n    print('adult')\n", 2),
    ("Python", "input arithmetic", "n=input()\nprint(n+5)\n", 2),
    ("Python", "none attribute", "x=None\nprint(x.value)\n", 2),
    ("Python", "none param", "def f(u):\n    return u.name\nprint(f(None))\n", 2),
    ("Python", "undefined", "total=1\nprint(totl)\n", 2),
    ("Python", "missing colon", "x=1\nif x>0\n    print(x)\n", 2),
    ("Python", "unclosed paren", "print('a'\nx=1\n", 1),
    ("Python", "bad indent", "def f():\nreturn 1\n", 2),
    ("Python", "return outside", "x=1\nreturn x\n", 2),
    ("Python", "infinite while", "i=0\nwhile i<5:\n    print(i)\n", 2),
    ("Python", "while True", "while True:\n    print(1)\n", 1),
    ("Python", "no base case", "def f(n):\n    return n*f(n-1)\nprint(f(3))\n", 1),
    ("Python", "missing argument", "def f(a,b):\n    return a+b\nprint(f(1))\n", 3),
    ("Python", "wrong operator", "def add(a,b):\n    return a-b\nprint(add(1,2))\n", 2),
    ("Python", "average precedence", "a=1\nb=2\naverage=a+b/2\nprint(average)\n", 3),
    ("Python", "is_even inverted", "def is_even(n):\n    return n%2==1\nprint(is_even(2))\n", 2),
    ("Python", "maybe undefined", "import sys\nif len(sys.argv)>1:\n    y=1\nprint(y)\n", 4),
    ("Python", "mutable default", "def f(a=[]):\n    a.append(1)\n    return a\nprint(f())\n", 1),
    # ── Python: correct ──
    ("Python", "list append", "items=[]\nitems.append(3)\nprint(items[0])\n", None),
    ("Python", "dict store", "d={}\nd['a']=1\nprint(d['a'])\n", None),
    ("Python", "passed collection", "def fill(x):\n    x.append(1)\nd=[]\nfill(d)\nprint(d[0])\n", None),
    ("Python", "guard return", "def avg(s):\n    if not s:\n        return 0\n    return sum(s)/len(s)\nprint(avg([]))\n", None),
    ("Python", "guard else", "def avg(s):\n    if len(s)==0:\n        return 0\n    else:\n        return sum(s)/len(s)\nprint(avg([]))\n", None),
    ("Python", "guard ternary", "def avg(s):\n    return sum(s)/len(s) if s else 0\nprint(avg([]))\n", None),
    ("Python", "guard and", "b=0\nif b and 10/b>1:\n    print('x')\n", None),
    ("Python", "guard param", "def div(a,b):\n    if b==0:\n        raise ValueError('zero')\n    return a/b\nprint(div(4,2))\n", None),
    ("Python", "guarded zero call", "def div(a,b):\n    if b!=0:\n        return a/b\n    return None\nprint(div(4,0))\n", None),
    ("Python", "reassigned", "n=0\nn=int(input())\nif n>0:\n    print(10/n)\n", None),
    ("Python", "counter", "count=0\ntotal=0\nfor i in [1,2]:\n    total+=i\n    count+=1\nprint(total/count)\n", None),
    ("Python", "try", "a=1\nb=0\ntry:\n    print(a/b)\nexcept ZeroDivisionError:\n    print('x')\n", None),
    ("Python", "try in function", "def f(a,b):\n    try:\n        return a/b\n    except ZeroDivisionError:\n        return None\nprint(f(1,0))\n", None),
    ("Python", "else raises", "def f(x):\n    if x:\n        y=1\n    else:\n        raise ValueError('no')\n    return y\nprint(f(1))\n", None),
    ("Python", "if elif else", "def f(x):\n    if x>1:\n        y=1\n    elif x>0:\n        y=2\n    else:\n        y=3\n    return y\nprint(f(1))\n", None),
    ("Python", "try assign return", "def f(s):\n    try:\n        v=int(s)\n    except ValueError:\n        return 0\n    return v\nprint(f('1'))\n", None),
    ("Python", "same condition twice", "import sys\nok=len(sys.argv)>1\nif ok:\n    y=1\nif ok:\n    print(y)\n", None),
    ("Python", "slash in strings", "print('km/0 ratio')\nx='a/b'  # 1/0\nprint(x)\n", None),
    ("Python", "percent format", "n=0\nprint('%d items' % n)\n", None),
    ("Python", "none then set", "def f(c):\n    r=None\n    for x in c:\n        if r is None or x>r:\n            r=x\n    return r\nprint(f([1]))\n", None),
    ("Python", "loop bound ok", "n=[1,2]\nfor i in range(len(n)-1):\n    print(n[i]+n[i+1])\n", None),
    ("Python", "while updates", "i=0\nwhile i<5:\n    i+=1\nprint(i)\n", None),
    ("Python", "while break", "while True:\n    s=input()\n    if s=='q':\n        break\n", None),
    ("Python", "factorial", "def fact(n):\n    if n<=1:\n        return 1\n    return n*fact(n-1)\nprint(fact(5))\n", None),
    ("Python", "class", "class Stack:\n    def __init__(self):\n        self.items=[]\n    def push(self,x):\n        self.items.append(x)\n    def pop(self):\n        if not self.items:\n            return None\n        return self.items.pop()\ns=Stack()\ns.push(1)\nprint(s.pop())\n", None),
    ("Python", "class none attr", "class Node:\n    def __init__(self,v):\n        self.v=v\n        self.next=None\nclass L:\n    def __init__(self):\n        self.head=None\n    def add(self,v):\n        n=Node(v)\n        if self.head is None:\n            self.head=n\n            return\n        c=self.head\n        while c.next:\n            c=c.next\n        c.next=n\nl=L()\nl.add(1)\nl.add(2)\n", None),
    ("Python", "comprehension", "n=[1,2,3]\nprint([x*2 for x in n if x>1], {k:v for k,v in {'a':1}.items()})\n", None),
    ("Python", "with file", "with open('f.txt') as f:\n    for line in f:\n        print(line.strip())\n", None),
    ("Python", "add ok", "def add(a,b):\n    return a+b\nprint(add(1,2))\n", None),
    ("Python", "star args", "def f(*a,**k):\n    return a,k\nprint(f(1,2,x=3))\n", None),
    ("Python", "lambda", "f=lambda a,b: a/b\nprint(f(1,2))\n", None),
    ("Python", "match", "def f(x):\n    match x:\n        case 1:\n            r='a'\n        case _:\n            r='b'\n    return r\nprint(f(1))\n", None),
    ("Python", "dict get default", "d={'a':1}\nv=d.get('b',0)\nprint(v+1)\n", None),
    ("Python", "global counter", "n=0\ndef inc():\n    global n\n    n+=1\ninc()\nprint(n)\n", None),
    ("Python", "flag guard", "def f(p):\n    ok = True\n    try:\n        v = int(p)\n    except ValueError:\n        ok = False\n    if ok:\n        print(v)\nf('1')\n", None),
    ("Python", "none default filled", "def f(t=None):\n    if t is None:\n        t = [1]\n    return t[0]\nprint(f())\n", None),
    ("Python", "module constant", "COLORS = ['a', 'b']\ndef pick(i):\n    return COLORS[i % len(COLORS)]\nprint(pick(5))\n", None),
    ("Python", "loop ends by exception", "def f(it):\n    try:\n        while True:\n            print(next(it))\n    except StopIteration:\n        pass\nf(iter([1]))\n", None),
    ("Python", "global set by call", "cache = None\ndef load():\n    global cache\n    cache = [1]\ndef get():\n    if cache is None:\n        load()\n    return cache.index(1)\nprint(get())\n", None),
    ("Python", "dynamic names", "globals().update({'a': 1})\nprint(a)\n", None),
    ("Python", "sorting", "def bubble(a):\n    n=len(a)\n    for i in range(n):\n        for j in range(0,n-i-1):\n            if a[j]>a[j+1]:\n                a[j],a[j+1]=a[j+1],a[j]\n    return a\nprint(bubble([3,1,2]))\n", None),

    # ── Java: defects ──
    ("Java", "div var", java("    int a = 10, b = 0;\n    System.out.println(a / b);\n"), 4),
    ("Java", "div method", java("    System.out.println(divide(10, 0));\n", "  static int divide(int a, int b) {\n    return a / b;\n  }\n"), 3),
    ("Java", "div literal", java("    int a = 10 / 0;\n    System.out.println(a);\n"), 3),
    ("Java", "oob", java("    int[] arr = {1, 2, 3};\n    System.out.println(arr[5]);\n"), 4),
    ("Java", "oob new", java("    int[] arr = new int[3];\n    arr[3] = 1;\n"), 4),
    ("Java", "off by one", java("    int[] a = {1, 2};\n    for (int i = 0; i <= a.length; i++) {\n      System.out.println(a[i]);\n    }\n"), 4),
    ("Java", "npe", java("    String s = null;\n    System.out.println(s.length());\n"), 4),
    ("Java", "missing semicolon", java("    int a = 10\n    System.out.println(a);\n"), 3),
    ("Java", "undefined", java("    System.out.println(total);\n"), 3),
    ("Java", "type", java("    int x = \"hello\";\n    System.out.println(x);\n"), 3),
    ("Java", "uninitialised", java("    int x;\n    System.out.println(x);\n"), 4),
    ("Java", "string ==", java("    String a = args[0];\n    if (a == \"yes\") System.out.println(a);\n"), 4),
    ("Java", "string == var", java("    String a = args[0];\n    String b = args[1];\n    if (a == b) System.out.println(a);\n"), 5),
    ("Java", "missing return", java("    f(1);\n", "  static int f(int x) {\n    if (x > 0) return 1;\n  }\n"), 4),
    ("Java", "infinite", java("    int i = 0;\n    while (i < 5) {\n      System.out.println(i);\n    }\n"), 4),
    ("Java", "stray semicolon", java("    int x = args.length;\n    if (x > 5);\n    {\n      System.out.println(x);\n    }\n"), 4),
    # ── Java: correct ──
    ("Java", "hello", java("    System.out.println(\"Hello\");\n"), None),
    ("Java", "other class name", "public class Student {\n  private final String name;\n  public Student(String n) { this.name = n; }\n  public String getName() { return name; }\n}\n", None),
    ("Java", "switch", java("    System.out.println(f(1));\n", "  static String f(int x) {\n    switch (x) {\n      case 1:\n        return \"a\";\n      case 2:\n        return \"b\";\n      default:\n        return \"c\";\n    }\n  }\n"), None),
    ("Java", "guarded div", java("    int a = 10, b = 0;\n    if (b != 0) {\n      System.out.println(a / b);\n    }\n"), None),
    ("Java", "caught div", java("    int a = 10, b = 0;\n    try {\n      System.out.println(a / b);\n    } catch (ArithmeticException e) {\n      System.out.println(\"zero\");\n    }\n"), None),
    ("Java", "counter", java("    int count = 0, sum = 0;\n    for (int i = 1; i <= 3; i++) {\n      sum += i;\n      count++;\n    }\n    System.out.println(sum / count);\n"), None),
    ("Java", "reassigned", java("    int b = 0;\n    b = args.length + 1;\n    System.out.println(10 / b);\n"), None),
    ("Java", "separate methods", java("    int b = 0;\n    System.out.println(b + f(4, 2));\n", "  static int f(int a, int b) {\n    return a / b;\n  }\n"), None),
    ("Java", "null checked", java("    String s = null;\n    if (args.length > 0) {\n      s = args[0];\n    }\n    if (s != null) {\n      System.out.println(s.length());\n    }\n"), None),
    ("Java", "null then new", java("    StringBuilder s = null;\n    s = new StringBuilder();\n    System.out.println(s.length());\n"), None),
    ("Java", "null compare", java("    String s = args.length > 0 ? args[0] : null;\n    if (s == null) System.out.println(\"none\");\n"), None),
    ("Java", "arrays", java("    int[] a = {1, 2, 3};\n    for (int i = 0; i < a.length; i++) {\n      System.out.println(a[i]);\n    }\n    System.out.println(a[0] + a[2]);\n"), None),
    ("Java", "comment", java("    // int x = 10 / 0;\n    String u = \"http://a/0\";\n    System.out.println(u);\n"), None),
    ("Java", "scanner", "import java.util.Scanner;\n\n" + java("    try (Scanner in = new Scanner(System.in)) {\n      int n = in.nextInt();\n      System.out.println(n * 2);\n    }\n"), None),

    # ── C: defects ──
    ("C", "div var", c("    int a = 10, b = 0;\n    printf(\"%d\\n\", a / b);\n"), 5),
    ("C", "div function", c("    printf(\"%d\\n\", divide(10, 0));\n", "int divide(int a, int b) {\n    return a / b;\n}\n"), 4),
    ("C", "oob", c("    int arr[3] = {1, 2, 3};\n    printf(\"%d\\n\", arr[5]);\n"), 5),
    ("C", "off by one", c("    int arr[3] = {1, 2, 3};\n    for (int i = 0; i <= 3; i++) {\n        printf(\"%d\\n\", arr[i]);\n    }\n"), 5),
    ("C", "null", c("    int *p = NULL;\n    printf(\"%d\\n\", *p);\n"), 5),
    ("C", "null write", c("    int *p = NULL;\n    *p = 5;\n"), 5),
    ("C", "scanf &", c("    int x = 0;\n    scanf(\"%d\", x);\n    printf(\"%d\", x);\n"), 5),
    ("C", "uninitialised", c("    int x;\n    printf(\"%d\", x);\n"), 5),
    ("C", "assign in if", c("    int x = 0;\n    scanf(\"%d\", &x);\n    if (x = 5) {\n        printf(\"five\");\n    }\n"), 6),
    ("C", "stray semicolon", c("    int x = 0;\n    scanf(\"%d\", &x);\n    if (x > 5);\n    {\n        printf(\"big\");\n    }\n"), 6),
    ("C", "missing semicolon", c("    int x = 1\n    printf(\"%d\", x);\n"), 5),
    ("C", "undeclared", c("    printf(\"%d\", total);\n"), 4),
    ("C", "gets", c("    char b[10];\n    gets(b);\n    puts(b);\n"), 5),
    ("C", "format", c("    int x = 1;\n    printf(\"%s\", x);\n"), 5),
    ("C", "use after free", c("    int *p = malloc(sizeof(int));\n    if (p == NULL) return 1;\n    *p = 1;\n    free(p);\n    printf(\"%d\", p[0]);\n"), 8),
    ("C", "leak", c("    int *p = malloc(sizeof(int));\n    if (p == NULL) return 1;\n    *p = 1;\n    printf(\"%d\", *p);\n"), 4),
    ("C", "infinite", c("    int i = 0;\n    while (i < 5) {\n        printf(\"%d\", 1);\n    }\n"), 5),
    ("C", "missing return", c("    printf(\"%d\", f(1));\n", "int f(int x) {\n    if (x > 0) return 1;\n}\n"), 5),
    # ── C: correct ──
    ("C", "hello", c("    printf(\"Hello\\n\");\n"), None),
    ("C", "unused variable", c("    int x = 1;\n    printf(\"Hello\\n\");\n"), None),
    ("C", "guarded", c("    int a = 10, b = 0;\n    scanf(\"%d\", &b);\n    if (b != 0) printf(\"%d\\n\", a / b);\n"), None),
    ("C", "malloc ok", c("    int *p = malloc(4 * sizeof(int));\n    if (p == NULL) return 1;\n    p[0] = 1;\n    printf(\"%d\", p[0]);\n    free(p);\n"), None),
    ("C", "pointer set", c("    int v = 3;\n    int *p = NULL;\n    p = &v;\n    printf(\"%d\", *p);\n"), None),
    ("C", "switch", c("    int x = 2;\n    switch (x) {\n    case 1:\n        puts(\"1\");\n        break;\n    case 2:\n        puts(\"2\");\n        break;\n    default:\n        puts(\"d\");\n    }\n"), None),
    ("C", "matrix", c("    int m[2][2] = {{1, 2}, {3, 4}};\n    for (int i = 0; i < 2; i++)\n        for (int j = 0; j < 2; j++)\n            printf(\"%d\", m[i][j]);\n"), None),
    ("C", "struct", c("    struct P p = {1, 2};\n    printf(\"%d\", p.x * p.y);\n", "struct P { int x; int y; };\n"), None),
    ("C", "comment", c("    // strcpy(a, b); x = 1 / 0;\n    printf(\"1/0 gets(x)\\n\");\n"), None),
    ("C", "pointer arithmetic", c("    int a[3] = {1, 2, 3};\n    int *p = a;\n    int s = 0;\n    for (int i = 0; i < 3; i++) {\n        s += *(p + i);\n    }\n    printf(\"%d\", s / 3);\n"), None),

    # ── JavaScript: defects ──
    ("JavaScript", "null", "const user = null;\nconst n = user.name;\nmodule.exports = n;\n", 2),
    ("JavaScript", "fare", "function calculateFare(farePerTicket, passengers) {\n  let totalFare = farePerTicket + passengers;\n  return totalFare;\n}\ncalculateFare(100, 2);\n", 2),
    ("JavaScript", "undeclared", "let total = 10;\nmodule.exports = tottal + total;\n", 2),
    ("JavaScript", "const", "const x = 1;\nx = 2;\nmodule.exports = x;\n", 2),
    ("JavaScript", "syntax", "function f(a {\n  return a;\n}\n", 1),
    ("JavaScript", "assign in if", "let a = 1;\nif (a = 2) {\n  a += 1;\n}\nmodule.exports = a;\n", 2),
    ("JavaScript", "stray semicolon", "let a = 1;\nif (a > 2);\n{\n  a += 1;\n}\nmodule.exports = a;\n", 2),
    ("JavaScript", "div", "const b = 0;\nconst c = 10 / b;\nmodule.exports = c;\n", 2),
    ("JavaScript", "div function", "function divide(a, b) {\n  return a / b;\n}\nconst r = divide(1, 0);\nmodule.exports = r;\n", 2),
    ("JavaScript", "oob", "const a = [1, 2];\nconst b = a[4];\nmodule.exports = b;\n", 2),
    ("JavaScript", "off by one", "const a = [1, 2];\nlet s = 0;\nfor (let i = 0; i <= a.length; i++) {\n  s += a[i];\n}\nmodule.exports = s;\n", 3),
    ("JavaScript", "infinite", "let i = 0;\nwhile (i < 3) {\n  Math.random();\n}\n", 2),
    ("JavaScript", "eval", "const r = eval('1+1');\nmodule.exports = r;\n", 1),
    # ── JavaScript: correct ──
    ("JavaScript", "arrows", "function add(a, b) {\n  return a + b;\n}\nconst r = [1, 2].filter(x => x > 1);\nif (r.some(x => x > 0)) {\n  add(1, 2);\n}\n", None),
    ("JavaScript", "do while", "let i = 0;\ndo {\n  i++;\n} while (i < 3);\nmodule.exports = i;\n", None),
    ("JavaScript", "class", "class Account {\n  balance = 0;\n  #pin = 1;\n  constructor(owner) {\n    this.owner = owner;\n  }\n  deposit(amount) {\n    if (amount <= 0) {\n      throw new Error('bad');\n    }\n    this.balance += amount;\n  }\n  get total() { return this.balance; }\n}\nconst a = new Account('x');\na.deposit(5);\n", None),
    ("JavaScript", "destructure", "const { a, b: c, ...rest } = { a: 1, b: 2, d: 3 };\nconst [x, y = 2] = [1];\nfunction f({ p, q }, [r]) {\n  return p + q + r;\n}\nmodule.exports = { a, c, rest, x, y, f };\n", None),
    ("JavaScript", "regex", "const re = /a\\/0/g;\nconst s = 'x'.replace(/[/]/g, '');\nmodule.exports = { re, s };\n", None),
    ("JavaScript", "template", "const n = 'a';\nconst t = `Hi ${n} / 0`;\nmodule.exports = t;\n", None),
    ("JavaScript", "module", "import fs from 'fs';\nimport { join as j } from 'path';\nexport const p = j('a', 'b');\nexport default function go() {\n  return fs.existsSync(p);\n}\n", None),
    ("JavaScript", "async", "const load = async (url) => {\n  try {\n    const res = await fetch(url);\n    return await res.json();\n  } catch (err) {\n    return err.message;\n  }\n};\nmodule.exports = load;\n", None),
    ("JavaScript", "for of", "const m = new Map([['a', 1]]);\nlet s = 0;\nfor (const [k, v] of m) {\n  s += v + k.length;\n}\nfor (const i in [1]) { s += Number(i); }\nmodule.exports = s;\n", None),
    ("JavaScript", "guarded", "function divide(a, b) {\n  if (b === 0) {\n    return null;\n  }\n  return a / b;\n}\nmodule.exports = divide(1, 0);\n", None),
    ("JavaScript", "null later", "let user = null;\nfunction set(u) {\n  user = u;\n}\nfunction name() {\n  return user ? user.name : '';\n}\nmodule.exports = { set, name };\n", None),
    ("JavaScript", "array push", "const a = [];\na.push(1);\nconst b = a[0];\nmodule.exports = b;\n", None),
    ("JavaScript", "multi const", "const a = 1,\n  b = 2,\n  c = a + b;\nlet d, e;\nd = c;\ne = d;\nmodule.exports = e;\n", None),
    ("JavaScript", "switch", "function f(x) {\n  switch (x) {\n    case 1:\n      return 'a';\n    default:\n      return 'b';\n  }\n}\nmodule.exports = f;\n", None),
]

IDS = [f"{lang}-{'ok' if line is None else 'bug'}-{name}" for lang, name, _, line in CASES]


def _bugs(result):
    from analyzers.common import is_bug
    return [f for f in result["findings"] if is_bug(f)]


@pytest.mark.parametrize("lang,name,code,line", CASES, ids=IDS)
def test_detection(lang, name, code, line):
    result = ANALYZERS[lang].analyze(code, "Main" + EXT[lang])
    bugs = _bugs(result)
    assert result["bugs_found"] == len(bugs)
    summary = [(f["line_number"], f["message"]) for f in bugs]
    if line is None:
        assert not bugs, f"false positive: {summary}"
    else:
        assert line in [f["line_number"] for f in bugs], f"missed line {line}: {summary}"


@pytest.mark.parametrize("lang,name,code,line", CASES, ids=IDS)
def test_language_is_not_overruled(lang, name, code, line):
    """A correctly labelled program is always analysed as what it is."""
    vr = validate_pipeline(code, "Main" + EXT[lang], lang)
    assert vr.may_proceed and vr.validated_language == lang


@pytest.mark.parametrize("lang,wrong", [("Python", "C"), ("Java", "Python"),
                                        ("C", "Python"), ("JavaScript", "Java")])
def test_wrong_label_is_corrected(lang, wrong):
    samples = {
        "Python": "def f(x):\n    if x:\n        return 1\n    return 2\nprint(f(1))\n",
        "Java": java("    System.out.println(\"a\");\n"),
        "C": c("    printf(\"a\");\n"),
        "JavaScript": "const f = (x) => x + 1;\nconsole.log(f(1));\nlet y = f(2);\n",
    }
    vr = validate_pipeline(samples[lang], "main" + EXT[wrong], wrong)
    assert vr.validated_language == lang
    assert vr.three_way_mismatch


@pytest.mark.parametrize("lang", list(ANALYZERS))
def test_crlf_does_not_shift_lines(lang):
    samples = {
        "Python": "a=1\nb=0\nprint(a/b)\n",
        "Java": java("    int a = 10\n    System.out.println(a);\n"),
        "C": c("    printf(\"%d\", total);\n"),
        "JavaScript": "let a = 1;\nconst f = (;\n",
    }
    unix = _bugs(ANALYZERS[lang].analyze(samples[lang], "Main" + EXT[lang]))
    dos = _bugs(ANALYZERS[lang].analyze(samples[lang].replace("\n", "\r\n"), "Main" + EXT[lang]))
    assert [f["line_number"] for f in unix] == [f["line_number"] for f in dos]


@pytest.mark.parametrize("lang", list(ANALYZERS))
@pytest.mark.parametrize("junk", ["{", "}}}}", "((((", "\"", "'", "/*", "`", "\x00", "if", "= / %", "é ü 漢"])
def test_never_crashes(lang, junk):
    ANALYZERS[lang].analyze(junk, "Main" + EXT[lang])
