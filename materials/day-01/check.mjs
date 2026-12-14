import {readFileSync} from 'node:fs';
const load = name => JSON.parse(readFileSync(new URL(name,import.meta.url),'utf8').replace(/^\uFEFF/,''));
const expected = ["Речная, 8",null,null,"Озёрная, 4",null,"Весенняя, 9","Лунная, 7Б","Вишнёвая, 2",null,null,"Садовая, 8",null];
const source=load('letters.json'), actual=load('registry.json');
if(!Array.isArray(actual)||actual.length!==12) throw Error('Нужен массив из 12 записей.');
let errors=0;
for(let i=0;i<12;i++){
 const {id,text}=source[i], a=actual[i], addr=expected[i];
 const issues=[];
 if(!a || a.id!==id || a.address!==addr || a.status!==(addr?'Готово':'Уточнить'))issues.push('номер, адрес или статус');
 if(!a || typeof a.evidence!=='string'||a.evidence.trim().length<3||!text.includes(a.evidence))issues.push('дословная цитата');
 if(issues.length){errors++; console.log(id+' · '+issues.join(', '))}
}
console.log('Совпало строк: '+(12-errors)+'/12. Смысл цитат проверьте вручную.');
process.exitCode=errors?1:0;
