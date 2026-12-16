function sectionNumber(n) {
  const digits="零一二三四五六七八九", units=["","十","百","千"];
  if(n===0)return digits[0];
  if(n>=10000)return sectionNumber(Math.floor(n/10000))+"万"+(n%10000?(n%10000<1000?"零":"")+sectionNumber(n%10000):"");
  let label="",gap=false;
  for(let power=3;power>=0;power--){
    const digit=Math.floor(n/10**power)%10;
    if(!digit){gap=Boolean(label);continue;}
    if(gap)label+="零";
    if(!(power===1 && digit===1 && !label))label+=digits[digit];
    label+=units[power];gap=false;
  }
  return label;
}
